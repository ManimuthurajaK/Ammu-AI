import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import ammu_capabilities as capabilities


def test_search_web_returns_parsed_untrusted_results(monkeypatch):
    class FakeResponse:
        text = (
            '<a class="result__a" href="https://example.com/">Example page</a>'
            '<a class="result__snippet">A short description</a>'
        )
        def raise_for_status(self):
            pass

    monkeypatch.setattr(capabilities.httpx, "get", lambda *args, **kwargs: FakeResponse())

    result = capabilities.search_web("Ammu assistant")

    assert "untrusted" in result.lower()
    assert "Example page" in result
    assert "https://example.com/" in result
    assert "A short description" in result


def test_read_webpage_strips_scripts_and_returns_visible_text(monkeypatch):
    monkeypatch.setattr(
        capabilities.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(None, None, None, None, ("93.184.216.34", 443))],
    )

    class FakeResponse:
        is_redirect = False
        headers = {"content-type": "text/html; charset=utf-8"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def raise_for_status(self):
            pass

        def iter_bytes(self):
            yield b"<h1>Visible heading</h1><script>hidden secret</script><p>Visible text</p>"

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def stream(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(capabilities.httpx, "Client", lambda **kwargs: FakeClient())

    result = capabilities.read_webpage("https://example.com/")

    assert "Visible heading" in result
    assert "Visible text" in result
    assert "hidden secret" not in result
    assert "Untrusted webpage text" in result


def test_read_webpage_rejects_private_network_addresses(monkeypatch):
    monkeypatch.setattr(
        capabilities.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(None, None, None, None, ("192.168.1.20", 443))],
    )

    with pytest.raises(ValueError, match="non-public"):
        capabilities.read_webpage("https://private.example/")


def test_read_webpage_rejects_nonstandard_https_ports():
    with pytest.raises(ValueError, match="standard HTTPS port"):
        capabilities.read_webpage("https://example.com:8443/")


def test_launch_allowed_app_never_runs_unlisted_commands(monkeypatch):
    calls = []
    monkeypatch.setattr(
        capabilities.subprocess,
        "Popen",
        lambda args, **kwargs: calls.append((args, kwargs)),
    )

    result = capabilities.launch_allowed_app("Notepad")

    assert result == "Started Notepad."
    assert calls == [(["notepad.exe"], {"shell": False})]
    with pytest.raises(ValueError, match="Notepad"):
        capabilities.launch_allowed_app("powershell")
    assert len(calls) == 1


def test_file_tools_are_restricted_and_mutations_need_confirmation(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    (tmp_path / "Desktop").mkdir()
    answers = iter(["no", "YES"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))

    cancelled = capabilities.manage_user_file(
        "create", "Desktop/note.txt", content="hello"
    )
    assert cancelled == "Cancelled; no file was created."
    assert not (tmp_path / "Desktop" / "note.txt").exists()

    created = capabilities.manage_user_file(
        "create", "Desktop/note.txt", content="hello"
    )
    assert created.startswith("Created ")
    assert (tmp_path / "Desktop" / "note.txt").read_text(encoding="utf-8") == "hello"
    assert capabilities.manage_user_file("read", "Desktop/note.txt") == "hello"
    assert "note.txt" in capabilities.manage_user_file("list", "Desktop")

    with pytest.raises(ValueError, match="limited to"):
        capabilities.manage_user_file("list", "C:/outside")


def test_file_delete_requires_confirmation_and_never_deletes_directories(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    target = desktop / "note.txt"
    target.write_text("hello", encoding="utf-8")
    answers = iter(["no", "YES"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))

    assert "Cancelled" in capabilities.manage_user_file("delete", "Desktop/note.txt")
    assert target.exists()
    assert "Deleted" in capabilities.manage_user_file("delete", "Desktop/note.txt")
    assert not target.exists()

    with pytest.raises(ValueError, match="files only"):
        capabilities.manage_user_file("delete", "Desktop")


def test_read_file_blocks_credentials(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    (desktop / ".env").write_text("API_KEY=secret", encoding="utf-8")

    with pytest.raises(ValueError, match="credentials"):
        capabilities.manage_user_file("read", "Desktop/.env")


def test_file_rename_cannot_create_credential_named_files(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    (desktop / "note.txt").write_text("hello", encoding="utf-8")

    with pytest.raises(ValueError, match="Credential-like"):
        capabilities.manage_user_file(
            "rename", "Desktop/note.txt", destination="api_key.txt"
        )


def test_file_rename_and_move_require_confirmation(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    desktop = tmp_path / "Desktop"
    documents = tmp_path / "Documents"
    desktop.mkdir()
    documents.mkdir()
    source = desktop / "note.txt"
    source.write_text("hello", encoding="utf-8")
    monkeypatch.setattr("builtins.input", lambda prompt: "YES")

    capabilities.manage_user_file(
        "rename", "Desktop/note.txt", destination="renamed.txt"
    )
    moved = capabilities.manage_user_file(
        "move", "Desktop/renamed.txt", destination="Documents"
    )

    assert "Moved" in moved
    assert not source.exists()
    assert not (desktop / "renamed.txt").exists()
    assert (documents / "renamed.txt").read_text(encoding="utf-8") == "hello"


def test_file_edit_append_replace_and_copy_require_confirmation(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    desktop = tmp_path / "Desktop"
    documents = tmp_path / "Documents"
    desktop.mkdir()
    documents.mkdir()
    target = desktop / "note.txt"
    target.write_text("Hello Ammu", encoding="utf-8")
    monkeypatch.setattr("builtins.input", lambda prompt: "YES")

    assert "Edit completed" in capabilities.manage_user_file(
        "edit", "Desktop/note.txt", content="Vanakkam Ammu"
    )
    assert target.read_text(encoding="utf-8") == "Vanakkam Ammu"

    assert "Append completed" in capabilities.manage_user_file(
        "append", "Desktop/note.txt", content="\nSecond line"
    )
    assert target.read_text(encoding="utf-8") == "Vanakkam Ammu\nSecond line"

    assert "Replace completed" in capabilities.manage_user_file(
        "replace",
        "Desktop/note.txt",
        destination="Second line",
        content="Nalla irukku",
    )
    assert target.read_text(encoding="utf-8") == "Vanakkam Ammu\nNalla irukku"

    assert "Copied" in capabilities.manage_user_file(
        "copy", "Desktop/note.txt", destination="Documents"
    )
    assert (documents / "note.txt").read_text(encoding="utf-8") == (
        "Vanakkam Ammu\nNalla irukku"
    )


def test_create_folder_requires_confirmation(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    monkeypatch.setattr("builtins.input", lambda prompt: "YES")

    result = capabilities.manage_user_file("create_folder", "Desktop/new-folder")

    assert "Created folder" in result
    assert (desktop / "new-folder").is_dir()


def test_reminders_are_persisted_listed_cancelled_and_delivered_once(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    created = capabilities.manage_reminders("create", "Take a break", minutes=5)
    reminder_id = created.split()[1]
    assert reminder_id
    assert "Take a break" in capabilities.manage_reminders("list")

    store = capabilities._reminder_store_path()
    reminders = json.loads(store.read_text(encoding="utf-8"))
    assert reminders[0]["id"] == reminder_id
    reminders[0]["due_at"] = (
        datetime.now(timezone.utc) - timedelta(minutes=1)
    ).isoformat()
    store.write_text(json.dumps(reminders), encoding="utf-8")

    assert capabilities._claim_due_reminders() == ["Take a break"]
    assert capabilities._claim_due_reminders() == []
    assert capabilities.manage_reminders("list") == "No pending reminders."


def test_reminders_can_be_cancelled(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    created = capabilities.manage_reminders("create", "Call home", minutes=5)
    reminder_id = created.split()[1]

    assert capabilities.manage_reminders("cancel", reminder_id=reminder_id) == (
        f"Cancelled reminder {reminder_id}."
    )
    assert capabilities.manage_reminders("list") == "No pending reminders."


def test_reminders_reject_invalid_durations():
    with pytest.raises(ValueError, match="between 1 minute and 7 days"):
        capabilities.manage_reminders("create", "Too soon", minutes=0)
