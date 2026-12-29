"""Read-only renderer. Only the bundled page is executable."""

import json
from importlib.resources import files
from pathlib import Path


def render_selection(snapshot: Path) -> str:
    data = json.loads(snapshot.read_text(encoding="utf8"))
    keys = {
        "models",
        "factors",
        "universe",
        "dates",
        "picks",
        "curves",
        "months",
        "rank",
        "book",
        "pair",
        "env",
        "corr",
    }
    if (
        not isinstance(data, dict)
        or data.get("format") != "selection-1"
        or not keys.issubset(data)
    ):
        raise ValueError("invalid study")
    template = files("quant_studio").joinpath("assets/selection.html").read_text("utf8")
    payload = json.dumps(
        data, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).replace("<", "\\u003c")
    return template.replace("__SELECTION__", payload)
