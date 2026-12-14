# Ammu

Windows-first voice and text assistant. Ollama runs the AI models
locally; speech recognition and ElevenLabs speech are optional online services.

## Windows setup

1. Install Python 3.12+ and Ollama.
2. From PowerShell in this folder, create an isolated environment and install dependencies:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

If `python` is not on PATH but Python 3.12 is installed in the standard per-user
location, create the environment with:

```powershell
& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -m venv .venv
```

3. Pull the main model and multilingual chat fallback, create a local environment
file, and check readiness:

```powershell
$ollama = Get-Command ollama -ErrorAction SilentlyContinue
if ($ollama) {
    ollama pull qwen3:4b
    ollama pull gemma3:4b
} elseif (Test-Path "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe") {
    & "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" pull qwen3:4b
    & "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" pull gemma3:4b
} else {
    throw "Ollama was not found. Install Ollama, then reopen PowerShell."
}
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
python main.py --doctor
```

4. Start voice mode or keyboard mode:

```powershell
python main.py
python main.py --text
```

Keyboard mode is useful if the microphone is unavailable. Speech recognition uses
Google's online service. By default, Ammu transcribes each utterance in Tamil and
English and selects the higher-confidence result, which can help with code-switching
and Tanglish. This sends the audio to Google twice; set `STT_LANGUAGE=ta-IN` or
`STT_LANGUAGE=en-IN` in `.env` to make one recognition request instead. The AI model
itself runs locally in Ollama. Qwen3 handles tool actions. Gemma 3 is a chat-only
fallback for a known analysis-like Qwen response and cannot call tools; set
`CHAT_FALLBACK_MODEL=` in `.env` to disable it.

## Optional ElevenLabs voice

Set a valid, newly rotated `ELEVENLABS_API_KEY` in your local `.env` to enable
ElevenLabs speech using the configured `ELEVENLABS_VOICE_ID` (defaults to the
requested voice). When the key is missing or the online TTS request fails, Ammu
uses the local `pyttsx3` voice instead.
ElevenLabs receives text that Ammu speaks, so leave the key unset to keep speech local.
The installed Windows voices are English-only; Tamil replies remain visible as text
unless a working multilingual ElevenLabs key is configured.
The configured voice ID is `mGboHvCVOXWYeFL8KTR0` ("Yazhini - Friendly & Warm
Customer Care"). ElevenLabs API authentication is working; speech playback requires
account character quota/credits; a `402 Payment Required` response means no usable
speech credits remain.

## What Ammu can do today

Ammu can chat in Tamil, English, or Tanglish; open websites; search DuckDuckGo; read
public HTTPS pages; launch Notepad, Calculator, Explorer, VS Code, or the default browser; and create, list, or cancel
one-time reminders. Web search sends the query to DuckDuckGo, and page reading sends
the requested URL to that site. Treat returned page text as untrusted.

File actions support create, edit, append, find/replace, copy, rename, move, delete,
and folder creation for the project and approved user folders. Mutation actions require
typing `YES`. Ammu never recursively deletes directories or reads/writes common
credential files.

File tools are limited to Desktop, Documents, and Downloads. They can list folders
and read supported text files, excluding common credential files. Creating, renaming,
moving, or deleting a file requires typing `YES` in the terminal. Ammu will not
overwrite files or delete folders. It has no unrestricted Windows control, arbitrary
command execution, messaging, or every feature described by the reference projects.
Reminders are saved under `%LOCALAPPDATA%\Ammu\reminders.json`, stay active while
Ammu is running, and are limited to seven days. An overdue saved reminder is delivered
when Ammu is next started.

Language accuracy depends on the selected model and speech-recognition quality.

The current `qwen3:4b` model has returned analysis-like text for some Tamil-script and
Tanglish prompts. Ammu uses Gemma 3 for chat-only fallback on that known pattern. A
short Tanglish prompt was answered in Tanglish in a live model test, but broad Tamil
and Tanglish accuracy is not yet confirmed. After a web search/read, if Qwen returns
analysis instead of a reply, Ammu surfaces the source snippet/page text rather than
asking another model to invent a summary. If the fallback model is unavailable,
Ammu asks you to retry in English.

The API is a Python project. The small browser client uses npm to bundle the
ElevenLabs browser SDK; it does not run a separate `npm run dev` server.

## Mobile browser voice app

The Vercel app serves a mobile voice PWA. It uses ElevenLabs Scribe v3 Live
for Tamil/English transcription and the configured ElevenLabs voice for replies.
Microphone capture requires HTTPS (or localhost while developing) and a user gesture.
The browser app asks for permission only after you tap **Start conversation** and
stops listening when the page is backgrounded or you tap **Stop**. It uses browser
echo cancellation, noise suppression, and automatic gain control; keep the app
foregrounded for continuous conversation.

The web app supports chat, public web search/read, opening validated HTTPS links,
and notes/reminders saved in that browser's local storage. Notes and reminders
require tapping **Save** before they are stored. Reminder alerts are best-effort
and require the page to remain open; mobile browsers may suspend background pages.
Launching native Android apps remains a Termux-only action.

To run the PWA locally, install the requirements and serve the FastAPI app:

```powershell
python -m pip install -r requirements.txt
npm install
npm run build
python -m uvicorn web_api:app --host 127.0.0.1 --port 8000
```

Open `http://localhost:8000` on the same device. For testing from a phone, use a
trusted HTTPS development tunnel; a plain LAN IP address is not a secure context.

## Vercel API and environment

Vercel loads the FastAPI app from `web_api.py`, which serves both the PWA and the
protected API. Add the following values in **Vercel → Project → Settings →
Environment Variables** for both **Production** and **Preview**. Do not upload `.env`
as a file or paste secrets into chat:

- `OPENAI_COMPATIBLE_BASE_URL`: HTTPS base URL for a reachable OpenAI-compatible
  chat-completions provider (for example, ending in `/v1`); required.
- `OPENAI_COMPATIBLE_API_KEY`: provider key, if required by that provider.
- `MODEL`: a model supported by that provider.
- `AMMU_API_TOKEN`: a random bearer token to protect chat, transcription-token, and
  speech endpoints. Enter the same token into the PWA; it is held only in the open
  browser tab and is not saved.
- `ELEVENLABS_API_KEY`: server-side key for Scribe transcription and TTS.
- `ELEVENLABS_VOICE_ID`: the voice ID to use for spoken replies.

`GEMINI_API_KEY` is not read directly by the current hosted API. If using Gemini,
configure its OpenAI-compatible endpoint in `OPENAI_COMPATIBLE_BASE_URL` and its key
as `OPENAI_COMPATIBLE_API_KEY`. The local `.env` is ignored by Git and is not
synchronized to Vercel. After changing environment variables, redeploy from Vercel.

The browser uses `POST /api/assistant`, `/api/scribe-token`, and `/api/tts`; all
require `Authorization: Bearer <AMMU_API_TOKEN>`. `GET /api/health` reports only
whether required settings are present, never their values. Web search/read are
restricted to public HTTPS pages. Open links, notes, and reminders are returned as
pending actions; the user must tap to open or save. The hosted app cannot access
desktop files/apps or run arbitrary commands.

## Secure Android / Termux mode

The Android route keeps the model and files on the phone. It uses a localhost
llama.cpp-compatible server; no Android cloud chat key is required for chat.
Install Termux and Termux:API, copy [ammu_mobile.py](mobile/ammu_mobile.py) and
[install_termux.sh](mobile/install_termux.sh), then run:

```sh
bash install_termux.sh
python ammu_mobile.py
```

Grant microphone, storage, and Termux:API permissions only for actions you want
Ammu to use. The mobile assistant is restricted to opening HTTPS/HTTP URLs, launching
apps, creating notes under `storage/shared/Ammu`, notifications, and clipboard text.
It does not make calls or SMS, access contacts or payments, delete files, or change
Android settings. Android package launching depends on the app package and may require
an explicit package-specific launcher intent.
