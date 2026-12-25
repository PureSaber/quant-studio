import json

from quant_studio.navigation import navigation
from quant_studio.research_map import render
from quant_studio.settings import configured_input, template_workspace, use_settings
from quant_studio.setup import empty_profile, profile_from_form, validate_shape
from quant_studio.templates import load_template, template_ids


def test_offline_and_live_home_are_distinct(tmp_path, monkeypatch):
    snapshot = tmp_path / "map.json"
    snapshot.write_text('{"rows":[]}', encoding="utf8")
    assert '"live":' not in render(snapshot)
    page = render(snapshot, tmp_path / "runs")
    data = json.loads(page.split('id="data">')[1].split("</script>")[0])
    assert {t["id"] for t in data["live"]["templates"]} == set(template_ids())
    links = data["live"]["links"]
    assert len(links) == len({key for key, _, _ in links}) == 9
    assert ["portfolio", "组合研究", "/portfolio"] in links
    monkeypatch.setenv("QUANT_STUDIO_MAP", str(snapshot))
    for active in (
        "durable",
        "projects",
        "portfolio",
        "experiments",
        "today",
        "delivery",
    ):
        links, label = navigation(active)
        assert links.count('aria-current="page"') == 1
        assert "研究成果" in links and label != "当前页面"


def test_host_tools_and_input_overrides_survive_form(tmp_path):
    values = {
        "python:quant-agent": ["agent"],
        "python:quant-workspace": ["ws"],
        "input:QUANT_INPUT_MERGER_EVENT_RESEARCH": ["events"],
        "input:QUANT_INSTITUTIONAL_INPUT": ["legacy"],
    }
    profile = profile_from_form({k: [str(tmp_path / v[0])] for k, v in values.items()})
    validate_shape(profile)
    assert set(profile["python_by_repo"]) == {"quant-agent", "quant-workspace"}
    with use_settings(profile):
        assert configured_input(load_template("merger-event-research")) == str(
            tmp_path / "events"
        )
        assert configured_input(load_template("options-hedged-portfolio")) == str(
            tmp_path / "legacy"
        )
        assert configured_input(load_template("synthetic-demo")) is None


def test_sample_checkout_is_scoped(tmp_path, monkeypatch):
    profile = empty_profile()
    profile["environment"]["QUANT_WORKSPACE_ROOT"] = str(tmp_path)
    pinned = str(tmp_path / "pinned")
    monkeypatch.setenv("QUANT_STUDIO_FIXTURE_ROOT", pinned)
    with use_settings(profile):
        assert template_workspace(load_template("futures-spread-fixture")) == pinned
        assert template_workspace(load_template("global-futures-research")) == str(
            tmp_path
        )
