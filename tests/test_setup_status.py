from quant_studio.setup import SettingsStore, SetupCheck, empty_profile
from quant_studio.setup_view import setup_body


def test_setup_uses_state_instead_of_translated_label(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    checks = [
        SetupCheck("翻译后的成功项", "Ready", True),
        SetupCheck("失败项", "可运行", False),
    ]
    page = setup_body(
        store, "token", profile=empty_profile(), reviewed=("preview", checks)
    )
    assert (
        page.index("翻译后的成功项")
        < page.index("其他入口与待处理项")
        < page.index("失败项")
    )
    assert "尚未验证数据内容" in page
    assert not store.path.exists()
