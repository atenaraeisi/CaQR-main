# CaQR pre-migration audit

The baseline started at `b44f773` on `main`, which matched `origin/main` after fetching. The compiler objectives and golden BV10 artifacts are inherited from that history. Published cleanup work uses `cleanup/aster-pre-qiskit-2.6.3`. The underlying QS selection and SR scheduling and routing logic retain their existing behavior.

| Verification | Result |
| --- | --- |
| Qiskit 0.45.3 and Python 3.12 | Original suite passed 29 tests. The cleanup suite passed 30, including a regression that captures the golden BV10 reuse chains without writing CLI output files. Legacy Qiskit APIs emit deprecation warnings. |
| ASTER plan parity | Width and chain parity matched the QS CLI in 8 of 8 cases across BV10, CC10, and alu-v0_27. The optional GidNET depth comparison matched in 3 of 8 cases. The observed depth gaps were 1 to 7 layers, with different circuit construction for the same plans. |
| Experiment smoke tests | Exported three BV10 plans. The seven historical QS batch inputs ran successfully. The measurement/reset audit reported BV10 and a deliberately missing input. |
| Qiskit 2.5.2 diagnostic | The original suite stopped at collection on `BasicAer`. With the semantics module omitted, the local snapshot containing the two pulse-import removals gave 18 passes and 6 failures. Failures covered the legacy `quantumregister` import, `QuantumCircuit.qasm()`, and SABRE metric generation. |
| Qiskit 2.6.3 diagnostic | The clean checkout hits legacy Pulse and `BasicAer` imports during collection. With the two local Pulse import removals and the semantics module omitted, the original non-semantic modules gave 20 passes and 4 failures. The remaining failures came from the legacy `quantumregister` import and `QuantumCircuit.qasm()`. |

## Retained local research files

These notes describe the first cleanup. The physical cleanup later moved the local results, extra benchmark inputs, notebook originals and checkpoints, and obsolete mapper helper into a sibling archive. Its manifest records the original paths, archive paths, and SHA-256 digests.

- A local backup reference points to the starting commit. A sibling snapshot preserves the original working files and research results, including the notebook outputs, experiment tables and figures, generated QASM, and scratch runs.
- The upstream-derived `circuit_analysis.py` and `quantum_utils.py` had two local edits removing unused Pulse imports. The edits are retained locally and in a standalone patch. The upstream repository has no explicit license file, so the new cleanup commits avoid distributing modified copies of those two source files.
- The 52 additional QASMBench-derived inputs and `benchmarks.zip` remain local pending provenance and redistribution review. Existing tracked benchmark and golden fixtures are part of the original remote history.
- `output/`, `output_v2/`, `temp_sweep/`, the plan catalog, benchmark selection table, analysis tables, and figures remain local. The exercise notebooks and scripts record how these artifacts were generated.
- `QRvsGid(final).ipynb` was byte-identical to the early GidNET comparison. The duplicate, notebook checkpoints, `Untitled.ipynb`, `Untitled1.ipynb`, and `experiments_fail.ipynb` remain local. The two distinct GidNET studies are archived as portable notebook source. The original execution counters and saved outputs are in the snapshot.
- The tracked Anaconda project database and a tracked notebook checkpoint were removed from the Git index and kept on disk. Python caches and local environment paths are ignored.
- The optional GidNET adapter was verified against the companion source. Its MIT notice is included with this repository. [Companion adapter and provenance](https://github.com/atenaraeisi/GidNET-Qubit-Reuse-Algorithm/blob/76223ef944f1b4af8102837ba2719e7340e0cc19/experiment3_pipeline_adapter.py)

## Qiskit 2.6.3 migration work

1. Resolve permissions for publishing changes to the inherited CaQR modules. Replace stale imports and use public bit APIs and `circuit.find_bit()`. Move legacy instruction tuple access to the named `CircuitInstruction` attributes.
2. Replace the removed `BasicAer` and `execute` paths in the semantic tests with a simulator that exercises measurement, reset, and classical control in the target SDK. Preserve the distributions and classical-bit ordering verified by the legacy tests.
3. Migrate QS, SR, validation, and the GidNET adapter and notebooks from `.qasm()`, `.c_if()`, and legacy condition access. Choose and test the interchange representation for conditional operations, including whether the relevant consumers can round-trip OpenQASM 2 or require OpenQASM 3. Preserve the conditions and ordering at reuse boundaries.
4. Recheck coupling-map handling, routed and translated metrics, and the seeded Qiskit SABRE baseline. Keep the pre- and post-basis metrics distinct and record version-dependent differences.
5. Rerun the golden QS tests, SR semantic and topology tests, and ASTER width, chain, and optional depth checks against the pinned 0.45.3 baseline. Validate the companion checkout and notebook kernels before updating the documented supported version. [Qiskit 1.0 changes](https://quantum.cloud.ibm.com/docs/en/guides/qiskit-1.0-features) · [Qiskit 2.0 migration guide](https://quantum.cloud.ibm.com/docs/en/guides/qiskit-2.0)
