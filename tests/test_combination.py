import json
from types import SimpleNamespace

import pytest

from quant_studio import QuantStudioError
from quant_studio.combination import forms, get_page, output, submit
from quant_studio.recipes import RecipeStore, _digest, recipe_template


def test_revision_missing_new_fields_remains_readable_but_not_executable(tmp_path):
    store = RecipeStore(tmp_path)
    rec = store.save("old", "a-share-four-factor", {})
    rec["config"].pop("layered_risk")
    rec["template_digest"] = "1" * 64
    rec.pop("revision")
    rev = _digest(rec)
    rec["revision"] = rev
    home = store.root / rec["id"]
    (home / f"{rev}.json").write_text(json.dumps(rec), encoding="utf8")
    (home / "HEAD").write_text(rev)
    assert "layered_risk" not in store.get(rec["id"])["config"]
    with pytest.raises(QuantStudioError, match="模板已变更"):
        recipe_template(store.get(rec["id"]))


def test_portfolio_form_includes_saved_weights_and_csrf():
    body = forms("csrf-1", {"weights": {"cn": 55}, "keys": ["cn", "cta"]})
    assert 'name="w_cn" value="55"' in body
    assert body.count('name="_csrf_token" value="csrf-1"') == 4
    assert 'value="cta" checked' in body
    assert 'value="arb" checked' not in body


def test_crypto_display_distinguishes_archived_compounding(tmp_path):
    req = {"kind": "crypto", "asset": "BTC"}
    result = {"kind": "crypto", "chart": [["2025-01-01", 1, 1], ["2025-01-02", 1.1, 1]]}
    path = tmp_path / "result.json"
    path.write_text(json.dumps(result), encoding="utf8")
    assert "历史结果按日复利计算" in output(tmp_path, req)
    result["pnl_basis"] = "fixed_capital"
    path.write_text(json.dumps(result), encoding="utf8")
    body = output(tmp_path, req)
    assert "按固定本金累加每日损益" in body
    assert "每 30 天全平重建" in body and "净额调整" in body
    assert "每日重建" not in body + forms("csrf-1", req)


def test_invalid_request_and_unknown_files(tmp_path):
    errors = []
    handler = SimpleNamespace(runs_root=tmp_path, send_error=errors.append)
    get_page(handler, "/portfolio/../private")
    get_page(handler, "/portfolio/" + "a" * 32 + "/config.json")
    assert errors == [404, 404]
    with pytest.raises(QuantStudioError, match="未知研究类型"):
        submit(handler, {"kind": ["unsupported"]})


def test_paper_series_keeps_previous_book_until_new_receipt(tmp_path, monkeypatch):
    from quant_studio import research_map

    monkeypatch.setattr(research_map, "_live", lambda root: {})
    monkeypatch.setenv("QUANT_STUDIO_PAPER_SERIES", "paper-20261225")
    snapshot = tmp_path / "map.json"
    snapshot.write_text(
        json.dumps({"markets": {"paper": {"count": 8}}}), encoding="utf8"
    )

    def paper():
        html = research_map.render(snapshot, tmp_path)
        return json.loads(html.split('id="data">', 1)[1].split("</script>", 1)[0])[
            "markets"
        ]["paper"]

    assert paper()["waiting"] and paper()["count"] == 8
    book = tmp_path / "phase4" / "markets" / "v1" / "paper-20261225"
    book.mkdir(parents=True)
    (book / "2026-12-25.json").write_text(
        json.dumps(dict(date="2026-12-25", nav=100, units={}, fills=[])),
        encoding="utf8",
    )
    current = paper()
    assert not current["waiting"] and current["count"] == 1
    assert current["nav"] == 100 and current["variants"][0]["count"] == 0
