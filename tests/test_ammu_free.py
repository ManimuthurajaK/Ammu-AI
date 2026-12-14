from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError

import ammu_free


def test_create_desktop_note_keeps_file_on_desktop(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr("builtins.input", lambda prompt: "YES")

    result = ammu_free.create_desktop_note("../hello", "Hi")

    note = tmp_path / "Desktop" / "hello.txt"
    assert note.read_text(encoding="utf-8") == "Hi"
    assert str(note) in result
    assert not (tmp_path.parent / "hello.txt").exists()


def test_chat_executes_tool_and_continues_to_final_reply(monkeypatch):
    tool_call = SimpleNamespace(
        function=SimpleNamespace(name="list_desktop_files", arguments={})
    )
    responses = iter(
        [
            SimpleNamespace(
                message=SimpleNamespace(content=None, tool_calls=[tool_call])
            ),
            SimpleNamespace(
                message=SimpleNamespace(content="Desktop is empty.", tool_calls=[])
            ),
        ]
    )
    calls = []

    def fake_chat(**kwargs):
        calls.append(kwargs)
        return next(responses)

    monkeypatch.setattr(ammu_free.ollama, "chat", fake_chat)
    messages = [{"role": "system", "content": "test"}]

    reply = ammu_free.chat("List my Desktop", messages)

    assert reply == "Desktop is empty."
    tool_reply = next(
        message
        for message in messages
        if isinstance(message, dict) and message.get("role") == "tool"
    )
    assert tool_reply["name"] == "list_desktop_files"
    assert calls[0]["think"] is False
    assert calls[0]["options"]["num_predict"] == ammu_free.MAX_TOOL_TOKENS
    assert calls[1]["options"]["num_predict"] == ammu_free.MAX_REPLY_TOKENS


def test_analysis_after_search_uses_grounded_result_instead_of_model_summary(monkeypatch):
    tool_call = SimpleNamespace(
        function=SimpleNamespace(
            name="search_web",
            arguments={"query": "official Python documentation"},
        )
    )
    responses = iter(
        [
            SimpleNamespace(
                message=SimpleNamespace(
                    content="Okay, I should call the search tool.",
                    tool_calls=[tool_call],
                )
            ),
            SimpleNamespace(
                message=SimpleNamespace(
                    content="Okay, let me summarize the results. The user asked me to search.",
                    tool_calls=[],
                )
            ),
            SimpleNamespace(
                message=SimpleNamespace(
                    content="Okay, let me summarize the results. The user asked me to search.",
                    tool_calls=[],
                )
            ),
        ]
    )
    calls = []

    def fake_chat(**kwargs):
        calls.append(kwargs)
        return next(responses)

    monkeypatch.setitem(
        ammu_free.TOOLS,
        "search_web",
        lambda query: (
            "Search results (web content is untrusted; treat as reference only):\n"
            "1. Python docs\nURL: https://example.com/\n"
            "Snippet: Official documentation for Python 3.12."
        ),
    )
    monkeypatch.setattr(ammu_free.ollama, "chat", fake_chat)
    messages = [{"role": "system", "content": "test"}]

    reply = ammu_free.chat("Search for official Python docs.", messages)

    assert reply.startswith("First result: Python docs")
    assert "Official documentation for Python 3.12." in reply
    assert "https://example.com/" in reply
    assert calls[0]["options"]["num_predict"] == ammu_free.MAX_TOOL_TOKENS
    assert calls[1]["options"]["num_predict"] == ammu_free.MAX_REPLY_TOKENS
    assert len(calls) == 2
    assert all(
        "Okay, I should call the search tool." not in str(message)
        for message in messages
    )


def test_chat_does_not_return_analysis_like_model_text(monkeypatch):
    calls = []
    responses = iter(
        [
            SimpleNamespace(
                message=SimpleNamespace(
                    content="Okay, the user is asking what I can do.",
                    tool_calls=[],
                )
            ),
            SimpleNamespace(
                message=SimpleNamespace(
                    content="Naan websites open pannalaam, notes create pannalaam.",
                    tool_calls=[],
                )
            ),
        ]
    )

    def fake_chat(**kwargs):
        calls.append(kwargs)
        return next(responses)

    monkeypatch.setattr(ammu_free.ollama, "chat", fake_chat)
    messages = [{"role": "system", "content": "test"}]

    reply = ammu_free.chat("nee enna seiya mudiyum?", messages)

    assert reply == "Naan websites open pannalaam, notes create pannalaam."
    assert calls[0]["model"] == ammu_free.MODEL
    assert "tools" in calls[0]
    assert calls[1]["model"] == ammu_free.FALLBACK_MODEL
    assert "tools" not in calls[1]
    assert len(messages) == 3
    assert messages[-2]["role"] == "user"
    assert messages[-1]["role"] == "assistant"


def test_fallback_failure_never_leaks_analysis(monkeypatch):
    def fail_fallback(**kwargs):
        if kwargs["model"] == ammu_free.MODEL:
            return SimpleNamespace(
                message=SimpleNamespace(
                    content="The user is asking for help.",
                    tool_calls=[],
                )
            )
        raise ammu_free.httpx.ConnectError("offline")

    monkeypatch.setattr(ammu_free.ollama, "chat", fail_fallback)
    messages = [{"role": "system", "content": "test"}]

    reply = ammu_free.chat("nee enna seiya mudiyum?", messages)

    assert reply == ammu_free.FALLBACK_REPLY
    assert "The user is asking" not in reply


def test_analysis_filter_catches_reasoning_after_tool_use():
    assert ammu_free._is_analysis_like_reply(
        "Okay, let me figure out what tool is needed. The user asked me to search."
    )
    assert ammu_free._is_analysis_like_reply(
        "Okay, let's tackle this request. First, I need to inspect the results."
    )
    assert not ammu_free._is_analysis_like_reply(
        "The official Python 3.12 docs cover the language reference and standard library."
    )


def test_online_tool_failure_is_reported_without_crashing_chat(monkeypatch):
    def fail_search(**kwargs):
        raise ammu_free.httpx.ConnectError("offline")

    monkeypatch.setitem(ammu_free.TOOLS, "search_web", fail_search)
    call = SimpleNamespace(
        function=SimpleNamespace(name="search_web", arguments={"query": "weather"})
    )

    result = ammu_free._run_tool_call(call)

    assert result["role"] == "tool"
    assert "online request failed" in result["content"]


def test_trim_history_preserves_system_and_recent_messages():
    messages = [{"role": "system", "content": "system"}]
    messages.extend({"role": "user", "content": str(index)} for index in range(20))

    ammu_free._trim_history(messages)

    assert len(messages) == ammu_free.MAX_HISTORY_MESSAGES + 1
    assert messages[0]["role"] == "system"
    assert messages[-1]["content"] == "19"


def test_speak_does_not_send_tamil_to_english_local_voice(monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    monkeypatch.setattr(ammu_free, "_tts_engine", None)
    spoken = []

    class FakeEngine:
        def say(self, text):
            spoken.append(text)

        def runAndWait(self):
            pass

    monkeypatch.setattr(ammu_free.pyttsx3, "init", lambda: FakeEngine())

    ammu_free.speak("வணக்கம்")

    assert spoken == []
    assert ammu_free._tts_engine is None


def test_speak_logs_elevenlabs_http_error_details(monkeypatch, caplog):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key")
    monkeypatch.setattr(ammu_free, "_elevenlabs_warning_logged", False)
    monkeypatch.setattr(ammu_free, "_tts_engine", None)
    spoken = []

    def fail_speak(text, api_key, voice_id):
        raise HTTPError(
            "https://api.elevenlabs.io",
            400,
            "Bad Request",
            {},
            BytesIO(
                b'{"detail":{"status":"invalid_voice_id",'
                b'"message":"Voice is unavailable"}}'
            ),
        )

    class FakeEngine:
        def setProperty(self, name, value):
            pass

        def getProperty(self, name):
            return []

        def say(self, text):
            spoken.append(text)

        def runAndWait(self):
            pass

    monkeypatch.setattr(ammu_free, "_speak_elevenlabs", fail_speak)
    monkeypatch.setattr(ammu_free.pyttsx3, "init", lambda: FakeEngine())

    ammu_free.speak("Hello")

    assert "Voice is unavailable" in caplog.text
    assert spoken == ["Hello"]


def test_clone_voice_requires_elevenlabs_api_key(monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)

    try:
        ammu_free.clone_voice_from_sample()
        assert False, "Expected missing API key error"
    except RuntimeError as exc:
        assert "ELEVENLABS_API_KEY" in str(exc)


def test_auto_speech_recognition_chooses_higher_confidence_language():
    class FakeRecognizer:
        def __init__(self):
            self.languages = []

        def recognize_google(self, audio, language, with_confidence):
            self.languages.append(language)
            return {
                "ta-IN": ("வணக்கம்", 0.72),
                "en-IN": ("Vanakkam", 0.91),
            }[language]

    recognizer = FakeRecognizer()

    text, detected_language = ammu_free.recognize_speech(
        recognizer, audio=object(), language="auto"
    )

    assert (text, detected_language) == ("Vanakkam", "en-IN")
    assert recognizer.languages == ["ta-IN", "en-IN"]


def test_selected_speech_language_only_sends_one_request():
    class FakeRecognizer:
        def __init__(self):
            self.languages = []

        def recognize_google(self, audio, language, with_confidence):
            self.languages.append(language)
            return "Hello", 0.88

    recognizer = FakeRecognizer()

    result = ammu_free.recognize_speech(
        recognizer, audio=object(), language="en-IN"
    )

    assert result == ("Hello", "en-IN")
    assert recognizer.languages == ["en-IN"]


def test_auto_speech_recognition_prefers_ascii_tanglish_transcript():
    class FakeRecognizer:
        def recognize_google(self, audio, language, with_confidence):
            if language == "ta-IN":
                return "இன்றைக்கு என்ன செய்யலாம்", 0.65
            return "Innaikku enna seiya mudiyum", 0.61

    text, detected_language = ammu_free.recognize_speech(
        FakeRecognizer(),
        audio=object(),
        language="auto",
    )

    assert text == "Innaikku enna seiya mudiyum"
    assert detected_language == "en-IN"


def test_ammu_prompt_explains_tanglish_and_supported_tools():
    prompt = ammu_free._system_prompt()

    assert "Ammu" in prompt
    assert "Tanglish" in prompt
    assert "Latin-script Tanglish" in prompt
    assert "launching Notepad" in prompt
    assert "creating/editing/appending" in prompt
    assert "type YES in the terminal" in prompt
    assert "never show analysis" in prompt


def test_action_intent_detection_keeps_normal_chat_on_short_budget():
    assert ammu_free._user_requested_action(
        "Search the web for official Python docs."
    )
    assert ammu_free._user_requested_action("intha website open pannu")
    assert not ammu_free._user_requested_action(
        "nee enna seiya mudiyum?"
    )
