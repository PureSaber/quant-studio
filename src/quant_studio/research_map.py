"""Render a local research snapshot, keeping data out of executable HTML."""

import json
from importlib.resources import files
from pathlib import Path


def _live(root):
    from quant_studio.experiments import ExperimentStore
    from quant_studio.navigation import STUDIO_LINKS
    from quant_studio.presentation import status_label
    from quant_studio.projects import ProjectStore
    from quant_studio.recipes import RecipeStore
    from quant_studio.templates import load_template, template_ids

    def index(store, fields):
        return [{key: row.get(key) for key in fields} for row in store.list()]

    runs = index(ExperimentStore(root), ["run_id", "title", "status"])
    for record in runs:
        record["status"] = status_label(record["status"])
    return {
        "links": STUDIO_LINKS,
        "projects": index(ProjectStore(root), ["id", "name"]),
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
