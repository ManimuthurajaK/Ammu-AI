"""Secure, local Android assistant for Termux."""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen


MODEL_URL = os.getenv("AMMU_MODEL_URL", "http://127.0.0.1:8080/v1/chat/completions").strip()
MODEL_NAME = os.getenv("AMMU_MODEL_NAME", "ammu-local").strip()
STORAGE_DIR = Path.home() / "storage" / "shared" / "Ammu"
SYSTEM_PROMPT = """
You are Ammu, a warm Tamil, English, and Tanglish spoken assistant.
Reply naturally like a casual human girl. Use short sentences and comfortable slang.
Never narrate analysis or claim an action succeeded.
For an Android action, return exactly one JSON object and no markdown:
{"action":"open_url","url":"https://example.com"}
{"action":"open_app","package":"com.example.app"}
{"action":"create_note","name":"name.txt","content":"..."}
{"action":"notify","title":"Ammu","message":"..."}
{"action":"clipboard","text":"..."}
{"action":"none","reply":"natural spoken reply"}
Allowed actions do not include calls, SMS, contacts, payments, deletion, or settings changes.
"""


def run_command(command: list[str], timeout: int = 20) -> str:
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"Command failed: {command[0]}")
    return result.stdout.strip()


def listen_once() -> str | None:
    language = os.getenv("AMMU_STT_LANGUAGE", "en-IN").strip()
    try:
        text = run_command(
            ["termux-speech-to-text", "-l", language],
            timeout=30,
        )
        return text.strip() or None
    except (RuntimeError, FileNotFoundError, subprocess.TimeoutExpired) as exc:
        print(f"Microphone unavailable: {exc}", file=sys.stderr)
        return None


def speak(text: str) -> None:
    api_key = os.getenv("ELEVENLABS_API_KEY", "").strip()
    voice_id = os.getenv("ELEVENLABS_VOICE_ID", "").strip()
    if api_key and voice_id:
        try:
            body = json.dumps(
                {
                    "text": text,
                    "model_id": "eleven_multilingual_v2",
                    "voice_settings": {
                        "stability": 0.42,
                        "similarity_boost": 0.78,
                        "style": 0.35,
                        "use_speaker_boost": True,
                    },
                }
            ).encode("utf-8")
            request = Request(
                f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/stream",
                data=body,
                headers={
                    "Accept": "audio/mpeg",
                    "Content-Type": "application/json",
                    "xi-api-key": api_key,
                },
                method="POST",
            )
            with urlopen(request, timeout=30) as response:
                audio = response.read()
            if audio:
                with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as temp_file:
                    temp_file.write(audio)
                    temp_path = temp_file.name
                subprocess.run(
                    ["termux-media-player", "play", temp_path],
                    check=True,
                    timeout=60,
                )
                Path(temp_path).unlink(missing_ok=True)
                return
        except Exception:
            pass

    try:
        subprocess.run(
            ["termux-tts-speak", "-l", os.getenv("AMMU_TTS_LANGUAGE", "ta-IN"), text],
            check=True,
            timeout=30,
        )
    except (FileNotFoundError, OSError, subprocess.CalledProcessError):
        print(text)


def chat(text: str, history: list[dict[str, str]]) -> str:
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(history[-10:])
    messages.append({"role": "user", "content": text})
    body = json.dumps(
        {
            "model": MODEL_NAME,
            "messages": messages,
            "temperature": 0.6,
            "max_tokens": 192,
        }
    ).encode("utf-8")
    request = Request(
        MODEL_URL,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=60) as response:
        result = json.loads(response.read().decode("utf-8"))
    return str(result["choices"][0]["message"]["content"]).strip()


def _safe_filename(name: str) -> str:
    clean = Path(name).name.strip()
    if not clean or clean in {".", ".."}:
        raise ValueError("Invalid note name")
    if not clean.lower().endswith(".txt"):
        clean += ".txt"
    return clean


def execute_action(raw_reply: str) -> str:
    raw_reply = raw_reply.strip()
    try:
        match = re.search(r"\{.*\}", raw_reply, flags=re.DOTALL)
        payload = json.loads(match.group(0) if match else raw_reply)
    except json.JSONDecodeError:
        return raw_reply

    action = str(payload.get("action", "none")).strip()
    if action == "open_url":
        url = str(payload.get("url", "")).strip()
        if not url.startswith(("https://", "http://")):
            return "Invalid or unsafe URL."
        run_command(["termux-open-url", url])
        return "Website opened."

    if action == "open_app":
        package = str(payload.get("package", "")).strip()
        if not re.fullmatch(r"[a-zA-Z0-9_.]+", package):
            return "Invalid app name."
        run_command(
            [
                "am",
                "start",
                "-a",
                "android.intent.action.MAIN",
                "-c",
                "android.intent.category.LAUNCHER",
                "-p",
                package,
            ]
        )
        return "App opened."

    if action == "create_note":
        name = _safe_filename(str(payload.get("name", "note")))
        content = str(payload.get("content", ""))
        STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        destination = STORAGE_DIR / name
        if destination.exists():
            return "A file with that name already exists."
        confirmation = input("Create this note? Type YES: ").strip()
        if confirmation != "YES":
            return "Note creation cancelled."
        destination.write_text(content, encoding="utf-8")
        return "Note created."

    if action == "notify":
        title = str(payload.get("title", "Ammu"))[:80]
        message = str(payload.get("message", ""))[:500]
        run_command(["termux-notification", "--title", title, "--content", message])
        return "Notification sent."

    if action == "clipboard":
        text = str(payload.get("text", ""))
        subprocess.run(["termux-clipboard-set"], input=text, text=True, check=True)
        return "Copied."

    if action == "none":
        return str(payload.get("reply", raw_reply)).strip()
    return "That action is not supported."


def main() -> int:
    history: list[dict[str, str]] = []
    print("Ammu mobile is ready.")
    speak("Ammu ready. Sollunga.")
    while True:
        text = listen_once()
        if text is None:
            text = input("You: ").strip()
        if not text:
            continue
        if text.lower() in {"exit", "quit", "stop", "vittu"}:
            speak("Bye.")
            return 0
        try:
            reply = chat(text, history)
            result = execute_action(reply)
        except Exception as exc:
            result = f"Could not complete that: {exc}"
        history.append({"role": "user", "content": text})
        history.append({"role": "assistant", "content": result})
        print(f"Ammu: {result}")
        speak(result)


if __name__ == "__main__":
    raise SystemExit(main())
