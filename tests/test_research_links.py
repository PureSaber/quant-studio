import importlib.metadata
import json

from quant_studio.environment_delivery import running_version
from quant_studio.projects import ProjectStore
from quant_studio.research_map import render


def test_source_process_has_a_readable_version(monkeypatch):
    def missing(*args):
        raise importlib.metadata.PackageNotFoundError("quant-studio")

    monkeypatch.setattr(importlib.metadata, "distribution", missing)
    info = running_version()
    assert "源码" in info["version"]
    assert info["installation"] is None


def test_link_by_project_id_and_surface_current_note(tmp_path):
    runs = tmp_path / "runs"
    projects = ProjectStore(runs)
    p = projects.save("同名", "测试问题")
    other = projects.save("同名", "不同的问题")
    (runs / ".research-links.json").write_text(json.dumps({"etf": {"id": p["id"]}}))
    projects.save(
        "更名",
        p["question"],
        project_id=p["id"],
        expected=p["revision"],
        notes="实验结论",
    )
    snapshot = tmp_path / "map.json"
    snapshot.write_text("{}")
    page = render(snapshot, runs)
    payload = json.loads(page.split('id="data">', 1)[1].split("</script>", 1)[0])
    records = {r["id"]: r for r in payload["live"]["projects"]}
    assert records[p["id"]]["market"] == "etf"
    assert records[p["id"]]["notes"] == "实验结论"
    assert "market" not in records[other["id"]]
