"""Render a local research snapshot, keeping data out of executable HTML."""

import json
from importlib.resources import files
from pathlib import Path


def _project_records(root, projects):
    from quant_studio import QuantStudioError
    from quant_studio.notebook_batches import NotebookBatchStore
    from quant_studio.notebook_metrics import load_metrics
    from quant_studio.notebooks import NotebookStore

    store = NotebookStore(root)
    batches = NotebookBatchStore(root)
    links = root / ".research-links.json"
    mapping = json.loads(links.read_text("utf8")) if links.is_file() else {}
    for project in projects:
        pid = project["id"]
        project["entries"] = []
        for market, ref in mapping.items():
            if ref["id"] == pid:
                project.update(market=market, template=ref.get("template"))
        try:
            by_run = {
                run: batch["id"]
                for batch in batches.list(pid)
                for candidate in batch["candidates"]
                for run in candidate["attempts"]
            }
            for record in store.list(pid):
                run = record["id"]
                item = {
                    "id": run,
                    "status": record["status"],
                    "batch": by_run.get(run),
                    "revision": record["project_revision"],
                    "date": record["created_at"],
                    "params": {},
                    "metrics": {},
                }
                project["entries"].append(item)
                if "inputs.json" in record["hashes"]:
                    inputs = store.artifact(pid, run, "inputs.json")
                    item["params"] = json.loads(inputs.read_text("utf8")).get(
                        "parameters", {}
                    )
                if (
                    record["status"] == "succeeded"
                    and "metrics.json" in record["artifacts"]
                ):
                    item["metrics"] = load_metrics(
                        store.artifact(pid, run, "metrics.json")
                    )
        except (OSError, ValueError, KeyError, QuantStudioError):
            project["warning"] = "部分实验记录无法核验，请打开项目查看。"
    return projects


def _live(root):
    from quant_studio.experiments import ExperimentStore
    from quant_studio.navigation import STUDIO_LINKS
    from quant_studio.presentation import status_label
    from quant_studio.projects import ProjectStore
    from quant_studio.recipes import RecipeStore
    from quant_studio.templates import load_template, template_ids

    def index(store, fields):
        return [{key: row.get(key) for key in fields} for row in store.list()]

    runs = index(
        ExperimentStore(root), ["run_id", "title", "status", "note", "template_id"]
    )
    for record in runs:
        record["state"] = record["status"]
        record["status"] = status_label(record["status"])
    return {
        "links": STUDIO_LINKS,
        "projects": _project_records(
            Path(root),
            index(
                ProjectStore(root),
                ["id", "name", "question", "notes", "recipes", "datasets"],
            ),
        ),
        "recipes": index(RecipeStore(root), ["id", "name", "template_id"]),
        "runs": runs,
        "templates": [
            {
                "id": key,
                "title": t.title,
                "summary": t.summary,
                "repo": t.metadata.get("workspace_repo", "内置"),
            }
            for key in template_ids()
            if (t := load_template(key))
        ],
    }


def render(snapshot: Path, runs_root: Path | None = None) -> str:
    template = files("quant_studio").joinpath("assets/research_map.html")
    payload = json.loads(snapshot.read_text("utf8"))
    if runs_root is not None:
        payload["live"] = _live(runs_root)
    safe = json.dumps(payload, ensure_ascii=False, allow_nan=False).replace(
        "<", "\\u003c"
    )
    return template.read_text("utf8").replace("__SNAPSHOT__", safe)
