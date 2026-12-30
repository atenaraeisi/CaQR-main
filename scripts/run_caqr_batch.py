"""Run the historical QS-CaQR sample and record active width, depth, and runtime."""

import argparse
import csv
from pathlib import Path
from time import perf_counter

from qiskit import QuantumCircuit

from caqr.modes.qs import run_qs_caqr
from scripts.caqr_hook import active_and_compaction


CIRCUITS = (
    "bv_n10.qasm", "cc_n10.qasm", "alu-v0_27.qasm", "alu-v2_30.qasm",
    "qft_10.qasm", "ising_model_10.qasm", "test3.qasm",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmarks", type=Path, default=Path("benchmarks"))
    parser.add_argument("--out", type=Path, default=Path("caqr_results.csv"))
    parser.add_argument("circuits", nargs="*", help="QASM filenames, defaulting to the historical sample")
    args = parser.parse_args()
    results = []
    failures = 0

    for name in args.circuits or CIRCUITS:
        path = args.benchmarks / name
        try:
            original = QuantumCircuit.from_qasm_file(str(path))
            target = max(2, int(original.num_qubits * 0.6))
            compiled = None

            def capture(circuit, _input_path, _reuse_map):
                nonlocal compiled
                compiled = circuit

            started = perf_counter()
            run_qs_caqr(str(path), target_qubits=target, output_writer=capture)
            elapsed = perf_counter() - started
            active, _ = active_and_compaction(compiled)
            results.append({
                "circuit": name,
                "orig_qubits": original.num_qubits,
                "target_k": target,
                "caqr_width": len(active),
                "orig_depth": original.depth(),
                "caqr_depth": compiled.depth(),
                "runtime_s": round(elapsed, 4),
            })
        except Exception as error:
            print(f"[fail] {name}: {error}")
            failures += 1

    if results:
        with args.out.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(results[0]))
            writer.writeheader()
            writer.writerows(results)
    print(f"{len(results)} circuits completed, {failures} failures")
    return int(failures > 0 or not results)


if __name__ == "__main__":
    raise SystemExit(main())
