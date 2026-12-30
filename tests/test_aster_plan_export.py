from pathlib import Path

from qiskit import QuantumCircuit

from caqr.modes import qs
from scripts.caqr_hook import active_and_compaction, capture_plan, chains_from_map_post


ROOT = Path(__file__).resolve().parents[1]


def test_capture_reuses_the_golden_bv10_chain_without_writing_files(tmp_path, monkeypatch):
    benchmark = ROOT / "benchmarks/bv_n10.qasm"
    original = QuantumCircuit.from_qasm_file(str(benchmark))
    monkeypatch.chdir(tmp_path)

    reuse_map = capture_plan(qs, str(benchmark), 1, 1, target_qubits=None)
    active, compaction = active_and_compaction(original)

    assert chains_from_map_post(active, compaction, reuse_map) == [list(range(9)), [9]]
    assert not (tmp_path / "output").exists()
