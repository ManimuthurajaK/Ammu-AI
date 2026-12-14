# Ammu Feature Matrix

## Reference checkouts

The repositories are available as shallow, read-only design references under
`reference/`. These folders are git-ignored and are not part of this project's
redistributable source.

| Project | Checkout | Snapshot commit | License evidence | Review status |
|---|---|---|---|---|
| ULTRON | `reference/ULTRON-main` | `857a45b` | Root `LICENSE`: CC BY-NC 4.0, attributed to MARK 56 / FatihMakes | README, root license, modules, and test filenames inspected |
| JARVIS-1121 | `reference/JARVIS-1121` | `ac06365` | Root `LICENSE`: CC BY-NC 4.0; `LICENSE-AK-MIT` applies only to qualifying AK-authored portions; see `NOTICE.md` and `THIRD_PARTY_NOTICES.md` | README, license/notice files, modules, and test filenames inspected |
| OpenJarvis | `reference/OpenJarvis` | `f433fa8` | Root `LICENSE`: Apache-2.0; no root `NOTICE` file found | README, license, source/test package layout inspected |
| OpenBot | `reference/OpenBot` | `2ee52d0` | Root `LICENSE`: MIT for the application template; README says CopilotKit Intelligence is separately licensed | README, license, application layout and test directories inspected |

This was a static, limited review of root documentation, licenses, and project
structure. No repository code, installers, or tests were run. Feature descriptions
below distinguish documented claims from verified runtime behavior; quality is not
certified. Transitive dependencies, bundled assets, and component-specific terms
require separate review before reuse.

## Supplied ZIP archive analysis

The three ZIPs in `Downloads/Jarvis/` were inventoried in place without extracting
or executing their contents. Feature descriptions come from their README files and
module/test filenames; this is not a line-by-line code audit.

| Archive | Inventory | Notable documented capabilities and review findings |
|---|---|---|
| `ULTRON-main-main.zip` | 281 files: 166 Python files, including provider, action, agent, memory, GUI, and voice-test modules; 46 WAV fixtures. | README describes interchangeable providers, Gemini Live/Whisper and TTS, memory, planner/background agents, research, desktop/browser/file actions, vision, HUD, routines, plugins, and security controls. Both the ZIP and its matching local checkout contain `config/api_keys.json`; its contents were deliberately not opened or copied. Treat any credentials in it as exposed and rotate them. |
| `JARVIS-1121-main.zip` | 162 files: 143 Python files, 24 test files, WhatsApp-specific modules and license/notice files. | README describes a Windows 11/Python desktop voice assistant and WhatsApp messaging/notification monitoring with opt-in fixed-template Away Mode and confirmation. It explicitly warns that UI matching and delivery are not guaranteed and that a clean installation needs more verification. |
| `OpenJarvis-main.zip` | 2,240 files: 1,451 Python files, 137 Rust files, 62 TSX files, 48 TypeScript files, 734 Python files under `tests/`. | README and source layout describe local-first engines, CLI/GUI, presets, skills, eight agent modes, memory/RAG, MCP, channels, scheduling, security, and evaluation/trace packages. Apache-2.0 root license is present. No code or tests were executed. |

## Feature inventory and decisions

| Feature area | Repositories with documented/source-tree evidence | Quality/readout | Ammu decision |
|---|---|---|---|
| Local/cloud model providers | ULTRON: provider registry, Gemini Live, Ollama and compatible engines. JARVIS-1121: Gemini Live and provider modules. OpenJarvis: local-first engines and multiple agents. OpenBot: configurable model providers. | Broad documented capability in ULTRON/OpenJarvis/OpenBot; JARVIS-1121 identifies itself as a Windows 11 beta. Not runtime-tested. | Keep Ollama as the default; implement independent provider adapters only when needed. |
| Speech input/output | ULTRON: Gemini Live, Whisper, Piper, ElevenLabs and voice profiles. JARVIS-1121: Gemini Live and voice interaction. OpenJarvis: speech package and spoken digest. OpenBot: no primary voice-assistant focus found in reviewed README. | ULTRON documents the broadest voice feature set; JARVIS-1121 documents real-time voice. Hardware/provider behavior not tested. | Reimplement offline speech and optional voice providers; do not copy source/assets from CC BY-NC projects. |
| Language interaction | The supplied archives describe multilingual voice/provider support, but do not establish reliable Tamil-English code-switching in this project. | Voice audio is transcribed online by Google's Tamil/English recognizer. Real `qwen3:4b` Tamil and Tanglish tests returned analysis-like text. On that known pattern, Ammu now uses a chat-only `gemma3:4b` fallback; a short Tanglish query succeeded, but broader Tamil/Tanglish accuracy and real voice recognition remain unverified. | Default to `ASSISTANT_NAME=Ammu` and `STT_LANGUAGE=auto`; keep Tamil, English, and Tanglish responses aligned with the user's input style. |
| Agents and task orchestration | ULTRON: planner/executor, agents, background tasks and deep research. OpenJarvis: eight agents across on-demand, scheduled and continuous modes. OpenBot: built-in and external AG-UI agents. JARVIS-1121: voice-driven actions. | Modular designs are documented and corresponding source/test trees exist; no tests were run for this review. | Ammu supports local one-time reminders (up to seven days) with persistence; defer general planning, background agents, and research workflows. |
| Desktop and browser automation | ULTRON: desktop, browser, system and file actions. JARVIS-1121: Windows UI Automation, WhatsApp messaging/notifications and guarded Away Mode. OpenJarvis: tools and sandbox packages. OpenBot: browser/computer tools behind policies and approvals. | JARVIS-1121 README explicitly warns that UI automation can be ambiguous and its beta needs further clean-install testing. OpenBot is a broader workspace, not a local voice assistant. | Ammu now searches/reads public web pages, launches only Notepad/Calculator, and limits file actions to Desktop/Documents/Downloads with typed confirmation for mutations. No arbitrary commands, unrestricted disk access, or messaging. |
| Memory and research | ULTRON: persistent memory, summaries, deep research. OpenJarvis: memory, local-document research, citations and learning/trace packages. OpenBot: durable conversations/memory through its separately licensed Intelligence layer. | OpenJarvis has dedicated source and test packages for these areas; implementation quality and benchmark claims were not independently validated. | Build local memory/RAG independently; avoid dependency on a separately licensed hosted/platform service. |
| UI and deployment | ULTRON/JARVIS-1121: desktop HUDs. OpenJarvis: CLI, browser GUI and packaged desktop options. OpenBot: web, desktop, mobile and team workspace. | OpenBot documents the widest surface area and governance; OpenJarvis documents CLI/GUI and native-Windows installation. No clean install was attempted. | Keep this project Windows-first and local; build its own simpler interface. |
| Security, permissions and approvals | OpenJarvis: security, sandbox and policy packages. OpenBot: identity, tool permissions, approvals, audit and fail-closed policy claims. JARVIS-1121: guarded send/preview flows and opt-in Away Mode. | Useful design references only; no security audit or behavior verification was performed. | Implement project-specific controls and test them; never treat upstream claims as proof of safety. |
| Skills, connectors and protocols | OpenJarvis: skills, MCP, channels and connectors. OpenBot: MCP and AG-UI integrations. ULTRON: plugins. JARVIS-1121: plugins. | Extensible architectures are documented, but imported skills/connectors carry their own trust and license risks. | Defer imports; require explicit approval and security/license review. |

## License and reuse decisions

- **ULTRON / JARVIS-1121:** CC BY-NC 4.0 prohibits commercial use of licensed
  material. Do not copy their code or assets; use high-level design ideas only and
  independently reimplement. JARVIS-1121's MIT notice is limited to eligible,
  independently authored AK portions and does not relicense upstream or third-party
  material. Its MediaPipe and CryptoJS asset terms are separately documented.
- **OpenJarvis:** Apache-2.0 permits reuse subject to its conditions. The checkout
  has a root `LICENSE` and no root `NOTICE` was found in the inspected tree. Before
  any reuse, review the exact files and their headers/notices, preserve the license
  and required attribution, and audit dependencies/assets.
- **OpenBot:** the root MIT license applies to the application source. Its README
  identifies CopilotKit Intelligence as separately licensed; personal local use
  requires a free local Intelligence license and production use may require a paid
  license. Do not treat the whole stack as dependency-free or freely redistributable.
  Additional skill folders in the checkout include their own license/notice files.
- No upstream source or assets were copied into Ammu. The checkouts remain under
  the git-ignored `reference/` directory.
