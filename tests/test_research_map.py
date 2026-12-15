import json

from quant_studio.research_map import render


def test_snapshot_round_trip(tmp_path):
    snapshot = tmp_path / "map.json"
    value = {"title": "</script><script>alert(1)</script>", "name": "研究"}
    snapshot.write_text(json.dumps(value), encoding="utf8")
    page = render(snapshot)
    assert value["title"] not in page
    data = page.split('id="data">', 1)[1].split("</script>", 1)[0]
    assert json.loads(data) == value
