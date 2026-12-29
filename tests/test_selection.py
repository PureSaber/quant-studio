import json

import pytest

from quant_studio.selection import render_selection


def test_selection_snapshot(tmp_path):
    target = tmp_path / "selection.json"
    target.write_text("{}", encoding="utf8")
    with pytest.raises(ValueError):
        render_selection(target)
    data = dict.fromkeys(
        [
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
        ],
        [],
    )
    data.update(format="selection-1", test="</script><img src=x>")
    target.write_text(json.dumps(data), encoding="utf8")
    page = render_selection(target)
    assert data["test"] not in page
    assert json.loads(page.split('id="payload">')[1].split("</script>")[0]) == data
