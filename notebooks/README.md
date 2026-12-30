# Research workflows

Open the notebooks in the Qiskit 0.45.3 environment and run the setup cell first. The notebooks locate the repository from the root or the `notebooks/` directory. Set `CAQR_DIR` if the kernel starts elsewhere. For Jupyter and the analysis cells, install the additional packages in that environment.

```sh
python -m pip install jupyterlab ipykernel pandas matplotlib scikit-learn pylatexenc
python -m ipykernel install --user --name caqr-qiskit045
python -m jupyter lab
```

- [CaQR smoke test](testingCaQR.ipynb) exercises QASM round-tripping, QS compilation, and validation. It writes generated QASM under `output/`.
- [QS target sweep](QS-experiment.ipynb) compares BV10 widths, depths, and routing metrics at several qubit budgets.
- [CaQR experiments](experiments.ipynb) preserves the broader exploratory runs, including older SR cells written before the current `--device` interface.
- [Early GidNET comparison](gidnet_vs_caqr_early.ipynb) preserves the initial width, depth, routing, and feature comparisons.
- [Comparison after the GidNET reset fix](gidnet_vs_caqr_reset_fixed.ipynb) preserves reset normalization, same-width selection, and stochasticity and feature analyses.

Set `GIDNET_DIR` to the absolute path of the companion checkout for the GidNET comparisons. The optional `CAQR_PY` environment variable overrides the interpreter used for compiler subprocesses. Use a scratch checkout for historical comparisons, which write tables and figures at the checkout root. Copy the needed historical files into the scratch checkout using the original relative paths in the local archive manifest. This includes the case-selection tables and generated QASM under `output/` and `output_v2/gidnet/` for the reset-fixed comparison. The archived notebooks retain their saved outputs. The exploratory studies have not been rerun end to end.

The companion project imports `retworkx` under its legacy name. In the CaQR environment, use `python -m pip install retworkx==0.17.1` for the optional GidNET notebook and depth comparison. Keep the pinned Qiskit 0.45.3 environment for the Experiment 3 adapter. Its source is preserved from the companion repository. [Adapter source](https://github.com/atenaraeisi/GidNET-Qubit-Reuse-Algorithm/blob/76223ef944f1b4af8102837ba2719e7340e0cc19/experiment3_pipeline_adapter.py) · [MIT notice](../docs/GidNET-MIT-LICENSE.txt)

## Research tools

Run the Python modules from the repository root. Use `--out output/<name>.csv` for generated tables after creating `output/`.

- `python -m scripts.caqr_hook` writes `circuit`, `plan_id`, `width`, `reuse_chains`, `source`, `requested_k`, `w1`, and `w2`. The chains are JSON arrays of compacted qubit indices in temporal order. Width is the number of chains, including singletons. The requested budget remains available even when the heuristic cannot attain it. The presence of a matching file in `--compact-dir` establishes catalog eligibility. Use files generated from the same original circuit and active-wire order.
- `python -m scripts.check_caqr_parity` checks the capture against the CLI's reported width and reuse-chain file in a temporary directory. Add `--gidnet-dir PATH` for historical depth comparison. Different placement of measurement and reset may give different depths for the same reuse plan. Use specific `--circuits` values for a quick check.
- `python -m scripts.run_caqr_batch` runs the historical seven-circuit QS sample or filenames supplied on the command line. It uses the historical 60% budget rule and reports declared input width and active output width in CSV.
- `python -m scripts.audit_gidnet_caqr_mr` reads original and compiled QASM files and counts conditional operations and measurement/reset adjacency per wire. Provide the benchmark list with `--bench-list`, the QASM directories with `--benchmarks`, `--caqr-dir`, and `--gidnet-dir`, and the CSV destination with `--out`. This is a structural audit. Its flattened control-flow view does not model mutually exclusive runtime paths.
- `bash scripts/run_benchmark.sh` runs the legacy QS compiler and validator over the benchmark directory. Run it from the root of a scratch checkout with an `output/` directory. It writes `benchmark_results.txt` at that checkout's root.
