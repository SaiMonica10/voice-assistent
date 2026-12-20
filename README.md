# ⚙️ JARVIS — Personal AI Assistant

> Inspired by Iron Man's JARVIS. Voice by ElevenLabs, brain by NVIDIA Nemotron 3.5 (free, via OpenRouter).

## ✨ What JARVIS Can Do

| Ability | Example |
|---|---|
| 🌍 **Web Search** | "Search for the best Python libraries for data science" |
| 📰 **Live News** | "What's in the news?" / "Any technology headlines?" |
| 🌤️ **Weather** | "What's the weather in Mumbai?" |
| 📅 **Calendar & Meetings** | "Add a meeting tomorrow at 3pm called Team Sync" / "What's on this week?" |
| 🎂 **Birthdays** | "Remember my friend's birthday is March 5th" |
| ⏰ **Proactive Reminders** | Speaks up on its own: "Heads up, Team Sync starts in 15 minutes" |
| 🛍️ **Best Deals** | "Find me the best deals on wireless earbuds" |
| ☀️ **Daily Briefing** | Weather + news + today's agenda, spoken at startup or on request |
| 💻 **Mac Control** | "Open VS Code" / "Open github.com" / "Take a screenshot" / "How's my battery?" |
| 💬 **Conversation** | Any general question or chat, by voice or typed in the web UI |

## 🏗️ Architecture

```
  Inputs (channels)                Core (stable framework)              Abilities (plugins)
 ┌──────────────────┐        ┌──────────────────────────────┐       ┌───────────────────────┐
 │ 🎤 Microphone    │──┐     │ Assistant  — turns, commands  │       │ tools/*.py            │
 │ ⌨️  Web UI / phone│──┼────▶│ Agent      — ReAct loop       │──────▶│ @tool functions,      │
 │ ⏰ Reminders     │──┘     │ LLMClient  — OpenRouter,      │       │ auto-discovered       │
 └──────────────────┘        │              retries, limits  │       └───────────────────────┘
                             │ EventBus   — status/messages  │──────▶ Web UI (WebSocket), logs
                             └──────────────────────────────┘
```

- **Channels** only call `assistant.handle(text)`; background services call `assistant.say(text)`.
- **Everything that happens** is published on the event bus; the web UI (and any future app) just subscribes.
- **New abilities** are plain functions in `tools/` — no other file changes.

## 🚀 Quick Start

### 1. Get your API keys

| Key | Needed? | Get it here |
|---|---|---|
| **OpenRouter** | Required (free model, no credit card) | [openrouter.ai/keys](https://openrouter.ai/keys) |
| **ElevenLabs** | Required for the voice (`VOICE_OUTPUT=false` to skip) | [elevenlabs.io](https://elevenlabs.io) |
| **OpenWeatherMap** | Optional — weather tool is off without it | [openweathermap.org/api](https://openweathermap.org/api) |

News and web search need no key (Google News RSS + DuckDuckGo).

### 2. Configure `.env`

```
OPENROUTER_API_KEY=your_openrouter_key
LLM_MODEL=nvidia/nemotron-3.5-lightning:free
ELEVENLABS_API_KEY=your_elevenlabs_key
WEATHER_API_KEY=your_weather_key
USER_NICKNAME=Boss
DEFAULT_CITY=Chennai
TIMEZONE=Asia/Kolkata
```

All other settings have defaults — see [config.py](config.py) for the full list.

### 3. Install and run

```bash
source venv/bin/activate
pip install -r requirements.txt
python server.py
```

Open **http://localhost:8000** for the live UI. Talk to JARVIS, or type in the box.
Say **"Goodbye JARVIS"** to stop listening, **"Clear memory"** to start a fresh conversation.

JARVIS remembers the conversation across restarts (saved in `data/jarvis.db`) and logs to `logs/jarvis.log` (rotated, with full error details). Both folders are gitignored. `LOG_LEVEL=DEBUG` in `.env` gives more detail.

### Run it in the background (optional, macOS)

```bash
scripts/jarvis-service.sh install     # starts now, at every login, and again after a crash
scripts/jarvis-service.sh status      # running? also shows http://localhost:8000/health
scripts/jarvis-service.sh restart     # after editing .env or pulling new code
scripts/jarvis-service.sh logs        # follow the log
scripts/jarvis-service.sh uninstall
```

Microphone access: macOS may not show its permission prompt for a background service, and voice input then fails (the log says so; the web UI keeps working). Either run `python server.py` once from Terminal and allow the microphone, or set `VOICE_INPUT=false` and use the web UI.

### 4. Google Calendar (optional — birthdays, meetings, reminders)

1. In [Google Cloud Console](https://console.cloud.google.com/), create a project and enable the **Google Calendar API**.
2. **OAuth consent screen** → External → add your Google account as a test user. Then click **Publish app**: logins for apps left in "Testing" expire every 7 days. (An unverified published app is fine for personal use.)
3. **Credentials → Create OAuth client ID → Desktop app** → download the JSON as `credentials.json` in the project folder (it's gitignored).
4. Sign in once:
   ```bash
   python -m integrations.google_calendar
   ```
   Run the same command whenever JARVIS says the calendar login expired.

## 🆓 Free-tier notes

The free model costs nothing but OpenRouter limits it per minute and per day (the daily limit is small for accounts that have never bought credits). Each question uses 1–3 requests (more if JARVIS calls tools). JARVIS handles limits for you:

- short per-minute limits and brief outages are retried automatically
- when the daily limit is hit, JARVIS says so and tells you when it resets
- at startup JARVIS only greets you. Set `BRIEFING_ON_STARTUP=true` to also hear a briefing (no AI requests; top headlines by default, or choose with `BRIEFING_STARTUP_SECTIONS=weather,news,agenda`)

Optional: `LLM_FALLBACK_MODELS` (comma-separated free models) lets OpenRouter switch models when the main one is overloaded.

## 📱 Using JARVIS from your phone

The web UI works on a phone browser. To reach it from your phone on the same Wi-Fi:

```
HOST=0.0.0.0
ACCESS_TOKEN=pick-a-long-random-string
```

Restart, then open `http://<your-mac's-ip>:8000/?token=<ACCESS_TOKEN>` on the phone once (the token is remembered). Use "Add to Home Screen" for an app icon. JARVIS refuses to start with `HOST=0.0.0.0` and no token, because anyone on the network could otherwise control your Mac.

## 🧩 Extending JARVIS

### Add an ability (tool)

Create a file in `tools/` — it's loaded automatically:

```python
# tools/jokes.py
from typing import Annotated, Literal
from core.tools import tool

@tool("Tell a joke on a topic.")
def tell_joke(
    topic: Annotated[str, "What the joke is about."],
    style: Annotated[Literal["pun", "one-liner"], "Kind of joke."] = "pun",
) -> str:
    return f"A {style} about {topic}: ..."
```

- The LLM schema comes from the signature: no default = required, `Literal` = choices, `Annotated` text = description.
- Return a string for the model to read. Raising is fine — the error is reported to the model, not the user.
- `@tool(..., enabled=lambda: bool(config.MY_KEY))` hides a tool until it can work.
- Arguments are type-checked and coerced; slow tools time out (`TOOL_TIMEOUT_SECONDS`); long output is trimmed.

### Add a background service

Like [services/reminders.py](services/reminders.py): a `run(assistant)` loop that calls `assistant.say(...)`, started as a thread in [server.py](server.py).

### Add a channel (e.g. a phone app)

Connect to the WebSocket `/ws` (with `?token=` when set). You receive `{"type": "status" | "message", ...}` events and send `{"type": "user_text", "text": "..."}`.

### Change personality

Edit `PERSONALITY` in [core/prompt.py](core/prompt.py). Don't list tools there — the model already sees them.

## 🧪 Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The tests use fakes for the LLM, Google Calendar, the microphone and the speaker, so they need no API keys or network access and never use your free OpenRouter quota. GitHub Actions runs them on every pull request and on every push to `main` ([.github/workflows/tests.yml](.github/workflows/tests.yml)). When you add a tool, add a test for it under `tests/`.

## 📁 Project Structure

```
voice-assistent/
├── server.py              # Entry point: web UI + WebSocket, starts voice loop & services
├── config.py              # Every setting (read from .env)
├── core/                  # The framework — rarely needs changes
│   ├── assistant.py       #   Turn handling, commands, say(); one lock so nothing talks over itself
│   ├── agent.py           #   ReAct loop, history trimming, rollback on failure
│   ├── llm.py             #   OpenRouter client: retries, rate/daily limits, friendly errors
│   ├── tools.py           #   @tool registry: schema generation, validation, parallel execution
│   ├── events.py          #   Thread-safe event bus (status + messages)
│   ├── prompt.py          #   Personality + live context (date/time, location)
│   ├── store.py           #   SQLite: conversation history + announced reminders
│   ├── log.py             #   Logging setup (console + rotating logs/jarvis.log)
│   └── text.py            #   Cleans replies for speech (no markdown)
├── tools/                 # Abilities — add files here
│   ├── search.py · news.py · weather.py · deals.py · briefing.py
│   ├── calendar_tool.py   #   Meetings & birthdays
│   └── system_control.py  #   Mac apps, URLs, screenshots, battery (macOS only)
├── integrations/
│   └── google_calendar.py # Google OAuth + calendar API (run it to sign in)
├── services/
│   └── reminders.py       # Proactive meeting/birthday announcements
├── voice/
│   ├── listener.py        # Speech-to-text (Google, free)
│   ├── speaker.py         # Text-to-speech (ElevenLabs)
│   └── loop.py            # Microphone channel
├── frontend/              # Web UI (works on phones)
├── scripts/
│   └── jarvis-service.sh  # Install/manage the macOS background service
└── tests/                 # pytest suite (fakes for LLM, calendar, audio)
```

## 🛣️ Roadmap

- [x] LLM brain with tool calling (Nemotron 3.5 via OpenRouter, free)
- [x] Web search, news, weather, Mac control
- [x] Google Calendar, proactive reminders, deals, daily briefing
- [x] Plugin framework, robust free-tier handling, typed input, phone-ready UI
- [x] Tests + CI, pinned dependencies, logging, state that survives restarts, background service
- [ ] Phone voice: talk and listen through the phone's mic and speaker
- [ ] Long-term memory (facts and notes you tell JARVIS)
- [ ] To-dos and quick reminders · push notifications to the phone
- [ ] Gmail summaries · wake word ("Hey JARVIS")
