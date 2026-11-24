from pathlib import Path
from src.evolution.archive import ParetoArchive
from src.evolution.nsga2 import Individual, ObjectiveVector


def test_archive_dominance_and_dedup(tmp_path: Path):
    archive = ParetoArchive(max_size=10)

    batch1 = [
        Individual("wf_1", ObjectiveVector(resolved_rate=0.60, avg_tokens=5000.0)),
        Individual("wf_2", ObjectiveVector(resolved_rate=0.40, avg_tokens=2000.0)),
        Individual("wf_3", ObjectiveVector(resolved_rate=0.50, avg_tokens=6000.0)),
    ]
    added1 = archive.update(batch1)
    assert added1 == 2
    assert [m.workflow_id for m in archive.members] == ["wf_1", "wf_2"]

    batch2 = [
        Individual("wf_4", ObjectiveVector(resolved_rate=0.45, avg_tokens=1800.0)),
        Individual("wf_1_dup", ObjectiveVector(resolved_rate=0.60, avg_tokens=5000.0)),
    ]
    added2 = archive.update(batch2)
    assert added2 == 1
    assert [m.workflow_id for m in archive.members] == ["wf_1", "wf_4"]

    out_file = tmp_path / "pareto_front.json"
    archive.save_json(out_file)
    assert out_file.exists()
    assert "wf_4" in out_file.read_text(encoding="utf-8")


def test_archive_capacity_truncation():
    archive = ParetoArchive(max_size=3)
    candidates = [
        Individual(f"wf_{i}", ObjectiveVector(resolved_rate=0.2 * i, avg_tokens=1000.0 * i))
        for i in range(1, 6)
    ]
    archive.update(candidates)
    assert len(archive) == 3
    kept_ids = {m.workflow_id for m in archive.members}
    assert "wf_1" in kept_ids
    assert "wf_5" in kept_ids
