import importlib.util
from pathlib import Path


MOBILE_PATH = Path(__file__).resolve().parents[1] / "mobile" / "ammu_mobile.py"
SPEC = importlib.util.spec_from_file_location("ammu_mobile", MOBILE_PATH)
ammu_mobile = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ammu_mobile)


def test_mobile_rejects_invalid_filename():
    try:
        ammu_mobile._safe_filename("")
        assert False
    except ValueError:
        pass


def test_mobile_rejects_non_http_url(monkeypatch):
    monkeypatch.setattr(
        ammu_mobile,
        "run_command",
        lambda command, timeout=20: "",
    )
    result = ammu_mobile.execute_action(
        '{"action":"open_url","url":"file:///sdcard/secret"}'
    )
    assert result == "Invalid or unsafe URL."
