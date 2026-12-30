"""Standalone structural audit: measurement/reset behavior.

Compares, per benchmark listed in extended_comparison.csv:
  - original circuit (benchmarks/)
  - fixed GidNET output (output_v2/gidnet/*_reuse.qasm)
  - QS-CaQR output (output/*_reuse.qasm)

Read-only: never modifies sources, never reruns tools, never overwrites
existing benchmark outputs. Only writes mr_audit_gidnet_vs_caqr.csv next
to this script.

Semantic rule (per qubit, order-sensitive, other-qubit ops ignored):
  For every reset, look at the most recent operation touching the SAME
  qubit before the reset:
    - "measure_then_reset" if that op is a measurement
    - "standalone_reset" otherwise
"""
import argparse
import csv
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH_DIR = ROOT / "benchmarks"
CAQR_DIR = ROOT / "output"
GIDNET_DIR = ROOT / "output_v2" / "gidnet"
BENCH_LIST = ROOT / "extended_comparison.csv"
OUT_CSV = ROOT / "mr_audit_gidnet_vs_caqr.csv"

DEBUG_BENCHMARKS = [
    "bv_n10.qasm",
    "cc_n10.qasm",
    "4mod5-bdd_287.qasm",
    "alu-v0_27.qasm",
    "ex1_226.qasm",
    "sym9_146.qasm",
    "test3.qasm",
]

try:
    import qiskit
    QISKIT_VERSION = qiskit.__version__
except Exception:
    qiskit = None
    QISKIT_VERSION = "unknown (import failed)"

def count_active_qubits(qc):
    active = set()

    for item in qc.data:
        for q in item.qubits:
            active.add(q)

    return len(active)

def get_condition_repr(op):
    """Return (has_condition: bool|None, repr_str).

    has_condition True/False, or None if undecodable ("condition_unknown").
    Never raises.
    """
    # Preferred modern/legacy public API
    for attr in ("condition", "_condition"):
        try:
            if hasattr(op, attr):
                val = getattr(op, attr)
                # callable property edge-case: do not call
                if callable(val) and not isinstance(val, (tuple, str, int)):
                    continue
                if val is not None:
                    return True, repr(val)
        except Exception as e:  # noqa: BLE001 - must not crash
            return None, f"condition_unknown({type(e).__name__})"
    # No condition attribute at all -> unconditional at this level
    # (caller may still mark conditional if inside a control-flow block)
    try:
        _ = op.name  # ensure op is sane
    except Exception:
        return None, "condition_unknown"
    return False, "None"


def is_control_flow(op):
    try:
        blocks = getattr(op, "blocks", None)
        return bool(blocks)
    except Exception:
        return False


def qubit_key(outer_circuit, q):
    try:
        return ("qidx", outer_circuit.find_bit(q).index)
    except Exception:
        try:
            return ("str", str(q))
        except Exception:
            return ("id", id(q))


def qubit_label(outer_circuit, q):
    try:
        idx = outer_circuit.find_bit(q).index
        return f"q[{idx}]"
    except Exception:
        try:
            return str(q)
        except Exception:
            return "q[?kwn]"


def iter_flat_ops(circuit, outer=None, in_conditional=False):
    """Yield dicts in program order, flattening control-flow blocks.

    Each item: {op, name, qubits, clbits, conditional, cond_repr}
    Control-flow container ops themselves are NOT yielded as gates;
    their bodies are yielded with conditional=True.
    """
    if outer is None:
        outer = circuit
    for inst in circuit.data:
        try:
            op = inst.operation
            qubits = list(inst.qubits)
            clbits = list(inst.clbits)
        except Exception:
            continue
        if is_control_flow(op):
            # Condition on the container itself (e.g. IfElseOp._condition)
            try:
                c_has, c_repr = get_condition_repr(op)
            except Exception:
                c_has, c_repr = None, "condition_unknown"
            try:
                blocks = op.blocks
            except Exception:
                blocks = []
            for b in blocks:
                try:
                    for sub in iter_flat_ops(b, outer=outer, in_conditional=True):
                        # propagate container condition info if sub was uncond
                        yield sub
                except Exception:
                    continue
            continue
        try:
            c_has, c_repr = get_condition_repr(op)
        except Exception:
            c_has, c_repr = None, "condition_unknown"
        if in_conditional:
            conditional = True
            # keep block-level marker in repr
            if c_repr == "None":
                c_repr = "None (inside control-flow block)"
        else:
            if c_has is None:
                conditional = None  # unknown
            else:
                conditional = bool(c_has)
        try:
            name = op.name
        except Exception:
            name = "unknown"
        yield {
            "op": op,
            "name": name,
            "qubits": qubits,
            "clbits": clbits,
            "conditional": conditional,
            "cond_repr": c_repr,
            "cond_known": c_has is not None,
        }


def analyze_circuit(circuit):
    """Collect per-circuit MR metrics + per-reset debug records."""
    n_qubits = circuit.num_qubits
    n_clbits = circuit.num_clbits
    try:
        depth = circuit.depth()
    except Exception:
        depth = ""
    flat = list(iter_flat_ops(circuit))
    measure_count = sum(1 for e in flat if e["name"] == "measure")
    reset_count = sum(1 for e in flat if e["name"] == "reset")

    cond_measure = uncond_measure = 0
    cond_reset = uncond_reset = 0
    unknown_cond = 0
    for e in flat:
        if e["name"] == "measure":
            if e["conditional"] is True:
                cond_measure += 1
            elif e["conditional"] is False:
                uncond_measure += 1
            else:
                unknown_cond += 1
                uncond_measure += 0  # keep unknown separate; do not inflate
        elif e["name"] == "reset":
            if e["conditional"] is True:
                cond_reset += 1
            elif e["conditional"] is False:
                uncond_reset += 1
            else:
                unknown_cond += 1

    # Semantic per-qubit tracking
    last_op = {}  # key -> (op_name, cond_repr)
    measure_then_reset = 0
    standalone_reset = 0
    reset_debug = []  # list of dicts
    reset_idx = 0
    for step, e in enumerate(flat):
        name = e["name"]
        if name not in ("measure", "reset"):
            # record as most-recent op for each touched qubit
            for q in e["qubits"]:
                try:
                    k = qubit_key(circuit, q)
                except Exception:
                    continue
                last_op[k] = (name, e["cond_repr"])
            continue
        if name == "measure":
            for q in e["qubits"]:
                try:
                    k = qubit_key(circuit, q)
                except Exception:
                    continue
                last_op[k] = ("measure", e["cond_repr"])
            continue
        if name == "reset":
            for q in e["qubits"]:
                reset_idx += 1
                try:
                    k = qubit_key(circuit, q)
                    lab = qubit_label(circuit, q)
                except Exception:
                    k = ("id", id(q))
                    lab = "q[?]"
                prev = last_op.get(k, (None, "None"))
                prev_name, prev_cond = prev
                if prev_name == "measure":
                    cls = "measure_then_reset"
                    measure_then_reset += 1
                else:
                    cls = "standalone_reset"
                    standalone_reset += 1
                reset_debug.append({
                    "reset_no": reset_idx,
                    "qubit": lab,
                    "prev_same_qubit_op": prev_name if prev_name else "NONE",
                    "prev_op_condition": prev_cond,
                    "reset_condition": e["cond_repr"],
                    "classification": cls,
                })
                last_op[k] = ("reset", e["cond_repr"])
    return {
        "num_qubits": n_qubits,
        "num_clbits": n_clbits,
        "depth": depth,
        "measure_count": measure_count,
        "reset_count": reset_count,
        "measure_then_reset": measure_then_reset,
        "standalone_reset": standalone_reset,
        "cond_measure": cond_measure,
        "uncond_measure": uncond_measure,
        "cond_reset": cond_reset,
        "uncond_reset": uncond_reset,
        "unknown_cond": unknown_cond,
        "reset_debug": reset_debug,
        "flat_len": len(flat),
    }


def analyze_original(circuit):
    n_declared = circuit.num_qubits
    touched = set()
    m = 0
    r = 0
    try:
        for inst in circuit.data:
            try:
                op = inst.operation
                nm = op.name
            except Exception:
                continue
            if nm == "measure":
                m += 1
            elif nm == "reset":
                r += 1
            for q in inst.qubits:
                try:
                    touched.add(circuit.find_bit(q).index)
                except Exception:
                    touched.add(str(q))
    except Exception:
        pass
    return {
        "declared_qubits": n_declared,
        "active_qubits": len(touched),
        "measure": m,
        "reset": r,
    }


def load_circuit(path):
    from qiskit import QuantumCircuit
    return QuantumCircuit.from_qasm_file(str(path))


def read_benchmark_names(path):
    names = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames and "Benchmark" in reader.fieldnames:
            for row in reader:
                b = (row.get("Benchmark") or "").strip()
                if b:
                    names.append(b)
        else:
            # fallback: first column
            f.seek(0)
            reader2 = csv.reader(f)
            header = next(reader2, [])
            for row in reader2:
                if row and row[0].strip() and row[0].strip() != "Benchmark":
                    names.append(row[0].strip())
    return names


def main():
    parser = argparse.ArgumentParser(description="Audit QASM measurement and reset structure")
    parser.add_argument("--benchmarks", type=Path, default=BENCH_DIR)
    parser.add_argument("--caqr-dir", type=Path, default=CAQR_DIR)
    parser.add_argument("--gidnet-dir", type=Path, default=GIDNET_DIR)
    parser.add_argument("--bench-list", type=Path, default=BENCH_LIST)
    parser.add_argument("--out", type=Path, default=OUT_CSV)
    args = parser.parse_args()

    print(f"Qiskit version: {QISKIT_VERSION}")
    try:
        import qiskit  # noqa: F401
    except Exception as e:
        print(f"ERROR: qiskit import failed: {e}")
        raise SystemExit(1)
    print(f"ROOT: {ROOT}")
    print(f"BENCH_DIR: {args.benchmarks}")
    print(f"CAQR_DIR: {args.caqr_dir}")
    print(f"GIDNET_DIR: {args.gidnet_dir}")
    print(f"BENCH_LIST: {args.bench_list}")

    bench_names = read_benchmark_names(args.bench_list)
    print(f"Benchmarks listed in {args.bench_list.name}: {len(bench_names)}")

    rows = []
    missing_gidnet = []
    missing_caqr = []
    missing_orig = []
    parse_failures = []  # (file, exception repr)

    # aggregates
    tot_g_m = tot_g_r = tot_c_m = tot_c_r = 0
    tot_g_mtr = tot_g_sr = tot_c_mtr = tot_c_sr = 0
    tot_g_cm = tot_g_um = tot_g_cr = tot_g_ur = 0
    tot_c_cm = tot_c_um = tot_c_cr = tot_c_ur = 0
    n_same_reset = n_same_measure = 0
    n_caqr_more_m = n_gid_more_m = 0
    n_g_sr_but_c_mtr = 0
    n_both_only_mtr = 0
    n_both_only_sr = 0
    diff_m_list = []  # (bench, caqr-gidnet)
    diff_r_list = []

    # debug store for representative benchmarks
    rep_debug = {}

    for bench in bench_names:
        stem = bench[:-5] if bench.endswith(".qasm") else bench
        orig_p = args.benchmarks / bench
        gid_p = args.gidnet_dir / f"{stem}_reuse.qasm"
        caqr_p = args.caqr_dir / f"{stem}_reuse.qasm"

        # original
        o_decl = o_act = o_m = o_r = ""
        if not orig_p.exists():
            missing_orig.append(bench)
        else:
            try:
                oc = load_circuit(orig_p)
                oa = analyze_original(oc)
                o_decl, o_act, o_m, o_r = oa["declared_qubits"], oa["active_qubits"], oa["measure"], oa["reset"]
            except Exception as e:
                parse_failures.append((str(orig_p), f"{type(e).__name__}: {e}"))
                print(f"PARSE FAIL original {bench}: {type(e).__name__}: {e}")

        # gidnet
        gc = g_vals = None
        if not gid_p.exists():
            missing_gidnet.append(bench)
        else:
            try:
                gc = load_circuit(gid_p)
                g_vals = analyze_circuit(gc)
            except Exception as e:
                parse_failures.append((str(gid_p), f"{type(e).__name__}: {e}"))
                print(f"PARSE FAIL gidnet {bench}: {type(e).__name__}: {e}")
                print(traceback.format_exc(limit=3))

        # caqr
        cc = c_vals = None
        if not caqr_p.exists():
            missing_caqr.append(bench)
        else:
            try:
                cc = load_circuit(caqr_p)
                c_vals = analyze_circuit(cc)
            except Exception as e:
                parse_failures.append((str(caqr_p), f"{type(e).__name__}: {e}"))
                print(f"PARSE FAIL caqr {bench}: {type(e).__name__}: {e}")
                print(traceback.format_exc(limit=3))

        def gv(k, default=""):
            return g_vals[k] if g_vals is not None else default

        def cv(k, default=""):
            return c_vals[k] if c_vals is not None else default

        if g_vals is not None:
            tot_g_m += g_vals["measure_count"]
            tot_g_r += g_vals["reset_count"]
            tot_g_mtr += g_vals["measure_then_reset"]
            tot_g_sr += g_vals["standalone_reset"]
            tot_g_cm += g_vals["cond_measure"]
            tot_g_um += g_vals["uncond_measure"]
            tot_g_cr += g_vals["cond_reset"]
            tot_g_ur += g_vals["uncond_reset"]
        if c_vals is not None:
            tot_c_m += c_vals["measure_count"]
            tot_c_r += c_vals["reset_count"]
            tot_c_mtr += c_vals["measure_then_reset"]
            tot_c_sr += c_vals["standalone_reset"]
            tot_c_cm += c_vals["cond_measure"]
            tot_c_um += c_vals["uncond_measure"]
            tot_c_cr += c_vals["cond_reset"]
            tot_c_ur += c_vals["uncond_reset"]

        if g_vals is not None and c_vals is not None:
            same_r = g_vals["reset_count"] == c_vals["reset_count"]
            same_m = g_vals["measure_count"] == c_vals["measure_count"]
            if same_r:
                n_same_reset += 1
            if same_m:
                n_same_measure += 1
            if c_vals["measure_count"] > g_vals["measure_count"]:
                n_caqr_more_m += 1
            if g_vals["measure_count"] > c_vals["measure_count"]:
                n_gid_more_m += 1
            if g_vals["standalone_reset"] > 0 and c_vals["measure_then_reset"] > 0:
                # closer to spec item 5: gidnet has standalone while caqr has mtr
                n_g_sr_but_c_mtr += 1
            if (g_vals["reset_count"] > 0 and c_vals["reset_count"] > 0
                    and g_vals["standalone_reset"] == 0 and c_vals["standalone_reset"] == 0):
                n_both_only_mtr += 1
            if (g_vals["reset_count"] > 0 and c_vals["reset_count"] > 0
                    and g_vals["measure_then_reset"] == 0 and c_vals["measure_then_reset"] == 0):
                n_both_only_sr += 1
            diff_m_list.append((bench, c_vals["measure_count"] - g_vals["measure_count"]))
            diff_r_list.append((bench, c_vals["reset_count"] - g_vals["reset_count"]))
            same_reset = same_r
            same_measure = same_m
        else:
            same_reset = same_measure = False

        rows.append({
            "Benchmark": bench,
            "original_declared_qubits": o_decl,
            "original_active_qubits": o_act,
            "original_measure": o_m,
            "original_reset": o_r,
            "GidNET_qubits": gv("num_qubits"),
            "GidNET_clbits": gv("num_clbits"),
            "GidNET_depth": gv("depth"),
            "GidNET_measure": gv("measure_count"),
            "GidNET_reset": gv("reset_count"),
            "GidNET_measure_then_reset": gv("measure_then_reset"),
            "GidNET_standalone_reset": gv("standalone_reset"),
            "GidNET_cond_measure": gv("cond_measure"),
            "GidNET_uncond_measure": gv("uncond_measure"),
            "GidNET_cond_reset": gv("cond_reset"),
            "GidNET_uncond_reset": gv("uncond_reset"),
            "GidNET_declared_qubits": gc.num_qubits if gc else "",
            "GidNET_active_qubits": count_active_qubits(gc) if gc else "",
            "CaQR_qubits": cv("num_qubits"),
            "CaQR_clbits": cv("num_clbits"),
            "CaQR_depth": cv("depth"),
            "CaQR_measure": cv("measure_count"),
            "CaQR_reset": cv("reset_count"),
            "CaQR_measure_then_reset": cv("measure_then_reset"),
            "CaQR_standalone_reset": cv("standalone_reset"),
            "CaQR_cond_measure": cv("cond_measure"),
            "CaQR_uncond_measure": cv("uncond_measure"),
            "CaQR_cond_reset": cv("cond_reset"),
            "CaQR_uncond_reset": cv("uncond_reset"),
            "CaQR_declared_qubits": cc.num_qubits if cc else "",
            "CaQR_active_qubits": count_active_qubits(cc) if cc else "",
            "same_width": (
                gc is not None
                and cc is not None
                and count_active_qubits(gc) == count_active_qubits(cc)
            ),
            "same_reset_count": same_reset,
            "same_measure_count": same_measure,
        })

        if bench in DEBUG_BENCHMARKS:
            rep_debug[bench] = {"gidnet": g_vals, "caqr": c_vals}

    fieldnames = ["Benchmark", "original_declared_qubits", "original_active_qubits",
                  "original_measure", "original_reset",
                  "GidNET_qubits", "GidNET_clbits", "GidNET_depth", "GidNET_measure",
                  "GidNET_reset", "GidNET_measure_then_reset", "GidNET_standalone_reset",
                  "GidNET_cond_measure", "GidNET_uncond_measure", "GidNET_cond_reset",
                  "GidNET_uncond_reset",
                  "GidNET_declared_qubits",
                  "GidNET_active_qubits",
                  "CaQR_qubits", "CaQR_clbits", "CaQR_depth", "CaQR_measure", "CaQR_reset",
                  "CaQR_measure_then_reset", "CaQR_standalone_reset", "CaQR_cond_measure",
                  "CaQR_uncond_measure", "CaQR_cond_reset", "CaQR_uncond_reset",
                  "CaQR_declared_qubits",
                  "CaQR_active_qubits",
                  "same_width", "same_reset_count", "same_measure_count"]
    with args.out.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

    n_audited = len(bench_names)
    print("\n================ SUMMARY ================")
    print(f"total benchmarks audited: {n_audited}")
    print(f"missing GidNET outputs: {len(missing_gidnet)}")
    if missing_gidnet:
        print("  " + ", ".join(missing_gidnet[:20]))
    print(f"missing CaQR outputs: {len(missing_caqr)}")
    if missing_caqr:
        print("  " + ", ".join(missing_caqr[:20]))
    print(f"missing originals: {len(missing_orig)}")
    if missing_orig:
        print("  " + ", ".join(missing_orig[:20]))
    print(f"parse failures: {len(parse_failures)}")
    for fp, err in parse_failures[:20]:
        print(f"  FAIL {fp}: {err}")

    print("\n--- aggregate operation totals ---")
    print(f"total GidNET measurements: {tot_g_m}")
    print(f"total GidNET resets: {tot_g_r}")
    print(f"total CaQR measurements: {tot_c_m}")
    print(f"total CaQR resets: {tot_c_r}")
    print(f"total GidNET measure_then_reset: {tot_g_mtr}")
    print(f"total GidNET standalone_reset: {tot_g_sr}")
    print(f"total CaQR measure_then_reset: {tot_c_mtr}")
    print(f"total CaQR standalone_reset: {tot_c_sr}")
    print(f"GidNET cond_measure={tot_g_cm} uncond_measure={tot_g_um} "
          f"cond_reset={tot_g_cr} uncond_reset={tot_g_ur}")
    print(f"CaQR cond_measure={tot_c_cm} uncond_measure={tot_c_um} "
          f"cond_reset={tot_c_cr} uncond_reset={tot_c_ur}")

    print("\n--- benchmark counts ---")
    print(f"1) same reset count: {n_same_reset}")
    print(f"2) same measurement count: {n_same_measure}")
    print(f"3) CaQR has more measurements than GidNET: {n_caqr_more_m}")
    print(f"4) GidNET has more measurements than CaQR: {n_gid_more_m}")
    print(f"5) GidNET has standalone reset but CaQR has measure_then_reset: {n_g_sr_but_c_mtr}")
    print(f"6) both tools have only measure_then_reset reuse boundaries: {n_both_only_mtr}")
    print(f"7) both tools have only standalone resets: {n_both_only_sr}")

    diff_m_list.sort(key=lambda x: x[1], reverse=True)
    diff_r_list.sort(key=lambda x: x[1], reverse=True)
    print("\n--- top 15 by (CaQR_measure - GidNET_measure) ---")
    for b, d in diff_m_list[:15]:
        print(f"  {b}: {d}")
    print("\n--- top 15 by (CaQR_reset - GidNET_reset) ---")
    for b, d in diff_r_list[:15]:
        print(f"  {b}: {d}")

    print("\n================ REPRESENTATIVE RESET DEBUG ================")
    for bench in DEBUG_BENCHMARKS:
        info = rep_debug.get(bench)
        if info is None:
            print(f"\n### {bench}: not in benchmark list, skipped")
            continue
        print(f"\n### {bench}")
        for tool in ("gidnet", "caqr"):
            vals = info[tool]
            label = "GidNET" if tool == "gidnet" else "CaQR"
            if vals is None:
                print(f"  [{label}] MISSING output or parse failure")
                continue
            print(f"  [{label}] qubits={vals['num_qubits']} clbits={vals['num_clbits']} "
                  f"depth={vals['depth']} measure={vals['measure_count']} reset={vals['reset_count']} "
                  f"mtr={vals['measure_then_reset']} sr={vals['standalone_reset']}")
            if not vals["reset_debug"]:
                print("    (no resets)")
            for rd in vals["reset_debug"][:12]:
                print(f"    reset #{rd['reset_no']} qubit: {rd['qubit']} "
                      f"previous_same_qubit_op: {rd['prev_same_qubit_op']} "
                      f"previous_op_condition: {rd['prev_op_condition']} "
                      f"reset_condition: {rd['reset_condition']} "
                      f"classification: {rd['classification']}")
            if len(vals["reset_debug"]) > 12:
                print(f"    ... ({len(vals['reset_debug']) - 12} more resets omitted)")

    print("\n================ DONE ================")
    print(f"Qiskit version: {QISKIT_VERSION}")
    print(f"CSV path: {args.out}")
    print(f"total rows: {len(rows)}")


if __name__ == "__main__":
    main()
