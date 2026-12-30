#!/usr/bin/env python3
"""Compare captured QS-CaQR plans with the CLI's emitted width and chains."""

import argparse
import importlib
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from qiskit import QuantumCircuit

from caqr.modes import qs
from scripts import caqr_hook as hook


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ADAPTER = "scripts.experiment3_pipeline_adapter"
WIDTH_MESSAGE = re.compile(r"We reuse \d+ qubits, and now a total of (\d+) logical qubits")


def run_cli(workdir, path, budget, w1, w2):
    # The legacy writer expects a benchmark named directory/file.qasm.
    input_dir = workdir / "benchmarks"
    input_dir.mkdir()
    (workdir / "output").mkdir()
    shutil.copy2(path, input_dir / "input.qasm")
    for include in path.parent.glob("*.inc"):
        shutil.copy2(include, input_dir / include.name)

    result = subprocess.run(
        [
            sys.executable, str(ROOT / "main.py"), "--mode", "qs",
            "-b", "benchmarks/input.qasm", "-k", str(budget),
            "-w1", str(w1), "-w2", str(w2),
        ],
        cwd=workdir, capture_output=True, text=True, check=False,
    )
    match = WIDTH_MESSAGE.search(result.stdout)
    if result.returncode or match is None:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "CaQR CLI failed")
    chains = {}
    for line in (workdir / "output/input_reuse_chain.txt").read_text().splitlines():
        head, *members = (int(qubit.strip()) for qubit in line.split("->"))
        chains[head] = members
    return int(match.group(1)), chains


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmarks", type=Path, required=True)
    parser.add_argument("--compact-dir", type=Path, required=True)
    parser.add_argument("--gidnet-dir", type=Path, help="GidNET checkout for the optional depth comparison")
    parser.add_argument("--circuits", default="", help="Comma-separated QASM filenames")
    parser.add_argument("--k-fracs", default="0.3,0.5,0.7")
    parser.add_argument("--w1", type=float, default=1)
    parser.add_argument("--w2", type=float, default=1)
    parser.add_argument("--adapter", default=DEFAULT_ADAPTER)
    args = parser.parse_args()

    adapter = None
    if args.gidnet_dir:
        sys.path.append(str(args.gidnet_dir.resolve()))
    adapter_name = args.adapter
    if adapter_name == "experiment3_pipeline_adapter":
        adapter_name = DEFAULT_ADAPTER
    if args.gidnet_dir or adapter_name != DEFAULT_ADAPTER:
        try:
            adapter = importlib.import_module(adapter_name)
        except ImportError as error:
            parser.error(f"Cannot load depth adapter {args.adapter!r}: {error}")

    fractions = [float(value) for value in args.k_fracs.split(",")]
    names = args.circuits.split(",") if args.circuits else sorted(
        path.name for path in args.benchmarks.glob("*.qasm")
    )
    compared = passed = depth_matches = failures = 0
    for name in names:
        path = args.benchmarks / name
        compact_path = args.compact_dir / name
        try:
            if not compact_path.is_file():
                raise FileNotFoundError(f"No matching compacted input: {compact_path}")
            original = QuantumCircuit.from_qasm_file(str(path))
            active, compaction = hook.active_and_compaction(original)
            compact_circuit = QuantumCircuit.from_qasm_file(str(compact_path)) if adapter else None
        except Exception as error:
            print(f"[fail] {name}: {error}")
            failures += 1
            continue

        for budget in hook.target_budgets(len(active), fractions):
            compared += 1
            try:
                reuse_map = hook.capture_plan(qs, str(path), args.w1, args.w2, budget)
                chains = hook.chains_from_map_post(active, compaction, reuse_map)
                with TemporaryDirectory(prefix="caqr-parity-") as temp:
                    workdir = Path(temp)
                    width_cli, map_cli = run_cli(workdir, path, budget, args.w1, args.w2)
                    if adapter is not None:
                        cli_circuit = QuantumCircuit.from_qasm_file(str(workdir / "output/input_reuse.qasm"))
                        depth_cli = cli_circuit.depth()
                        depth_adapter = adapter.build_dynamic_circuit(compact_circuit, chains).depth()

                agrees = len(chains) == width_cli and reuse_map == map_cli
                passed += agrees
                label = "ok" if agrees else "mismatch"
                details = f"captured width={len(chains)}, CLI width={width_cli}, chains match={reuse_map == map_cli}"
                if adapter is not None:
                    depth_matches += depth_adapter == depth_cli
                    details += f", reconstructed depth={depth_adapter}, CLI depth={depth_cli}"
                print(f"[{label}] {name} k={budget}: {details}")
            except Exception as error:
                print(f"[fail] {name} k={budget}: {error}")
                failures += 1

    print(f"Width and chain parity: {passed}/{compared}")
    if adapter is not None:
        print(f"Depth parity: {depth_matches}/{compared}")
    return int(failures > 0 or not compared or passed != compared)


if __name__ == "__main__":
    raise SystemExit(main())
