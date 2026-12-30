# CaQR for ASTER

CaQR reuses qubits by introducing measurement and reset into quantum circuits. This repository retains the Qubit Saving implementation from the original public CaQR repository and adds an independent Phase 1 implementation of SWAP Reduction for regular circuits. Cite the CaQR paper by Fei Hua et al., ASPLOS 2023, when using this work. [CaQR paper](https://doi.org/10.1145/3582016.3582030) · [Original CaQR implementation](https://github.com/ruadapt/CaQR)

| Variant | Objective and scope |
| --- | --- |
| **QS-CaQR** (`--mode qs`, default) | Greedily reduces the number of active quantum wires. The local `-k` option gives the heuristic a stopping target. It may finish above or below that target, and the original QASM register declarations are retained. |
| **SR-CaQR** (`--mode sr`) | Uses a device coupling graph to schedule operations, insert SWAPs, and reclaim physical qubits. This local implementation covers the regular-circuit branch described in the paper. |

## Installation and compatibility

Use Python 3.12 in a fresh virtual environment. The requirements pin the legacy Qiskit SDK and the numerical and graph packages used for this baseline.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

On Windows, create the environment with `py -3.12 -m venv .venv` and activate it with `.\.venv\Scripts\Activate.ps1`. Use `requirements.txt` for a compiler-only installation.

| Qiskit | Status |
| --- | --- |
| **0.45.3** | Supported and tested with Python 3.12 on Windows. The original 29 tests pass, and a regression test covers the ASTER capture path. |
| **2.5.2** | Diagnostic run only. The full suite stops at the `BasicAer` import. Running the original non-semantic modules separately exposed legacy imports, QASM export, and SABRE baseline failures. |
| **2.6.3** | Migration target. The clean checkout stops at legacy Pulse and `BasicAer` imports. With the local Pulse import removals applied, the original non-semantic modules expose further CLI import and QASM export failures. |

See the [pre-migration audit](docs/PRE_MIGRATION_AUDIT.md) for results and the migration checklist.

## Run the compilers

Run these commands from the repository root. Create `output/` before using the legacy QS writer. In PowerShell, use `New-Item -ItemType Directory -Force output`.

```sh
mkdir -p output
python main.py --mode qs -b benchmarks/bv_n10.qasm -v 0
python validate.py bv_n10

python main.py --mode sr -b tests/fixtures/sr_reuse_example.qasm --device devices/test_line_3.json -v 1
```

QS writes `*_reuse.qasm`, `*_reuse_map.txt`, and `*_reuse_chain.txt`. The legacy writer takes benchmark paths in the form `directory/file.qasm`. Omitting `-k` lets the heuristic continue while it finds reuse pairs. The BV10 regression then uses two active wires. `-w1` and `-w2` set the reuse heuristic weights, which default to 1. `validate.py` performs the legacy QS QASM comparison.

SR requires `--device` and writes `*_sr.qasm`, `*_sr_report.json`, and `*_sr_mapping.txt`. The report includes routed and basis-translated metrics alongside a local seeded Qiskit SABRE comparison. The sample device JSON files describe synthetic topologies, and SR routing treats coupling as undirected. Configuration fields used by notebook experiments record synthetic error rates and durations. See the [SR Phase 1 reproduction notes](docs/SR_REPRODUCTION_NOTES.md).

## ASTER reuse-plan experiments

ASTER uses this repository as a source of QS-CaQR candidate plans alongside GidNET. The export calls the same QS compiler as the CLI and captures its ordered reuse map. It adds singleton chains for active wires without reuse and indexes all chains into the companion project's compacted QASM inputs. Use matching original and compacted circuits built with GidNET's `make_plans.py`.

Run the tools from the repository root. Set the compacted input path to match the location of your GidNET checkout. The example assumes adjacent checkouts and the `output/` directory created above.

```sh
python -m scripts.check_caqr_parity --benchmarks benchmarks --compact-dir ../GidNET-Qubit-Reuse-Algorithm/benchmarks_compact --circuits bv_n10.qasm
python -m scripts.caqr_hook --benchmarks benchmarks --compact-dir ../GidNET-Qubit-Reuse-Algorithm/benchmarks_compact --circuits bv_n10.qasm --out output/caqr_plans.csv
```

Width and chain parity are required. The optional GidNET comparison measures reconstructed circuit depth. Existing ASTER callers can still run `python caqr_hook.py` or import `caqr_hook`. The [research workflow notes](notebooks/README.md) document the catalog fields, optional dependencies, and experiment tooling. [GidNET research companion](https://github.com/atenaraeisi/GidNET-Qubit-Reuse-Algorithm)

## Repository layout

| Path | Contents |
| --- | --- |
| `main.py`, `validate.py`, `caqr_hook.py` | Compiler and validator entry points and ASTER exporter compatibility entry point. |
| `circuit_analysis.py`, `quantum_utils.py` | Legacy compiler modules. |
| `caqr/modes/`, `caqr/reuse_mapping.py` | Mode dispatch, QS reuse loop, and reuse-map construction. |
| `caqr/sr/`, `caqr/device.py` | SR preprocessing, scheduling, routing, metrics, validation, and topology loading. |
| `benchmarks/`, `devices/` | OpenQASM 2 benchmark inputs and synthetic target-device examples. |
| `tests/` | Legacy tests, small circuit fixtures under `fixtures/`, and golden QS outputs under `golden/`. |
| `scripts/` | ASTER plan export and parity checks, GidNET adapter, QS batch runners, and measurement/reset audit. |
| `notebooks/` | CaQR experiments and GidNET comparisons. |
| `docs/` | Reproduction and migration notes, audit, and the GidNET adapter license notice. |
| `references/` | Citation and local copy instructions for the original CaQR paper. |

## Known limitations

- QS uses legacy Qiskit bit APIs, classical conditions, and OpenQASM 2 export. The reuse target is heuristic, and reported active width can differ from the QASM register size.
- SR accepts one- and two-qubit unitary operations with at most one terminal measurement per logical qubit. Its regular-circuit path rejects mid-circuit measurement, reset, classical conditions, control flow, and wider gates in the input. The QAOA branch and calibration-aware scoring remain future work.
- The local Qiskit SABRE comparison depends on Qiskit version and input size. Treat the small-circuit semantic tests and the historical experiment notebooks as evidence for their recorded configurations.

## Provenance and redistribution

The QS lineage comes from `ruadapt/CaQR`. This repository introduced the mode split, independent SR Phase 1 implementation, QS target budget, and ASTER tooling. The retained GidNET compilation adapter comes from the companion repository and carries its [MIT notice](docs/GidNET-MIT-LICENSE.txt). The [original CaQR repository](https://github.com/ruadapt/CaQR) provides no explicit license file. The licensing status of inherited CaQR source and benchmark files should be confirmed before broader redistribution.
