#!/usr/bin/env python3
"""Export QS-CaQR reuse chains in the ASTER experiment catalog format."""

import argparse
import csv
import json
from pathlib import Path

from qiskit import QuantumCircuit

from caqr.modes import qs


def active_and_compaction(qc):
    """Use the same sorted active-wire indices as GidNET's make_plans.py."""
    active = sorted({qc.find_bit(q).index for item in qc.data for q in item.qubits})
    return active, {original: compact for compact, original in enumerate(active)}


def capture_plan(qs_module, benchmark_path, w1, w2, target_qubits):
    """Capture the reuse map from the same QS compiler called by the CLI."""
    def capture(_circuit, _input_path, reuse_map):
        nonlocal captured
        captured = reuse_map

    captured = None
    qs_module.run_qs_caqr(
        benchmark_path, 0, w1, w2, target_qubits=target_qubits, output_writer=capture
    )
    if captured is None:
        raise RuntimeError("QS-CaQR did not emit a reuse plan")
    return captured


def chains_from_map_post(active_original, o2n, map_post):
    chains = [[head, *members] for head, members in map_post.items()]
    covered = {qubit for chain in chains for qubit in chain}
    chains.extend([qubit] for qubit in active_original if qubit not in covered)
    compact = [[o2n[qubit] for qubit in chain] for chain in chains]
    if sorted(qubit for chain in compact for qubit in chain) != list(range(len(o2n))):
        raise ValueError("Reuse chains do not partition the active qubits")
    return compact


def target_budgets(active_count, fractions):
    budgets = (max(1, round(active_count * fraction)) for fraction in fractions)
    return [budget for budget in dict.fromkeys(budgets) if budget < active_count]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmarks", type=Path, required=True)
    parser.add_argument("--compact-dir", type=Path, required=True,
                        help="Directory of matching QASM files compacted by make_plans.py")
    parser.add_argument("--out", type=Path, default=Path("caqr_plans.csv"))
    parser.add_argument("--k-fracs", default="0.3,0.5,0.7")
    parser.add_argument("--w1", type=float, default=1)
    parser.add_argument("--w2", type=float, default=1)
    parser.add_argument("--circuits", default="", help="Comma-separated QASM filenames")
    args = parser.parse_args()
    fractions = [float(value) for value in args.k_fracs.split(",")]
    selected = set(args.circuits.split(",")) if args.circuits else None
    rows = []
    failed = 0

    for path in sorted(args.benchmarks.glob("*.qasm")):
        if selected is not None and path.name not in selected:
            continue
        if not (args.compact_dir / path.name).is_file():
            print(f"[skip] {path.name}: no matching file in --compact-dir")
            continue
        try:
            active, compaction = active_and_compaction(QuantumCircuit.from_qasm_file(str(path)))
        except Exception as error:
            print(f"[fail] {path.name}: {error}")
            failed += 1
            continue
        for budget in target_budgets(len(active), fractions):
            try:
                reuse_map = capture_plan(qs, str(path), args.w1, args.w2, budget)
                chains = chains_from_map_post(active, compaction, reuse_map)
            except Exception as error:
                print(f"[fail] {path.name} k={budget}: {error}")
                failed += 1
                continue
            rows.append({
                "circuit": path.name,
                "plan_id": f"CaQR_qs_k{budget}",
                "width": len(chains),
                "reuse_chains": json.dumps(chains),
                "source": "caqr_qs",
                "requested_k": budget,
                "w1": args.w1,
                "w2": args.w2,
            })
            print(f"[ok] {path.name} k={budget} -> width {len(chains)}")

    if rows:
        with args.out.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    print(f"{len(rows)} plans exported, {failed} failures")
    return int(not rows or failed > 0)


if __name__ == "__main__":
    raise SystemExit(main())
