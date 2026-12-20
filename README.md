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

The first time, open the sign-in link printed in the terminal (or run `python -m core.security`). After that, **http://localhost:8000** opens the live UI. Talk to JARVIS, or type in the box.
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

The web UI works in iPhone Safari. Every device signs in once (see Security below).

**Recommended: Tailscale** (free). It works from anywhere, uses HTTPS, and JARVIS never faces the open internet:

1. Install Tailscale on the Mac and the iPhone, and sign in to the same account on both.
2. On the Mac: `tailscale serve --bg 8000`. It prints an address like `https://my-mac.tail1234.ts.net`. Keep `HOST=127.0.0.1`.
3. Run `scripts/jarvis-service.sh login`, then open your sign-in link on the phone with the Tailscale address in place of `http://localhost:8000`.
4. In Safari, tap Share → **Add to Home Screen** for an app icon.

If the phone shows "Signed out" straight after signing in, add `ALLOWED_ORIGINS=https://my-mac.tail1234.ts.net` (your address) to `.env` and restart.

**Home Wi-Fi only:** set `HOST=0.0.0.0`, restart, and sign in on the phone at `http://<your-mac's-name-or-ip>:8000/?token=...`. Traffic is unencrypted, so only use this on a network you trust.

## 🔒 Security

- **Sign-in on every device.** Run `scripts/jarvis-service.sh login` (or `python -m core.security`) for your sign-in link and open it once in each browser. JARVIS then keeps an HttpOnly session cookie and removes the token from the address bar. The token is `ACCESS_TOKEN` in `.env`, or a strong one generated into `data/access_token`. **To sign out every device** (for example, if a phone is lost), change or delete it and restart.
- **Other websites can't reach JARVIS.** WebSocket connections from any other site are refused, even from your own signed-in browser.
- **Sensitive actions wait for your "yes".** Adding or cancelling calendar events (including sending invites) and opening links run only after you answer yes, by voice or text, within 2 minutes. This is enforced in code, so neither the AI model nor text hidden in a web page can confirm for you. Mark a new tool the same way with `@tool(..., confirm="...")`.
- **Web content is treated as information, not instructions,** in the AI's rules.
- **Limits:** 20 messages a minute per connection (`MAX_MESSAGES_PER_MINUTE`) and 2000 characters per message.
- **Browser hardening:** a strict Content Security Policy, no embedding in other sites, no referrer leaks.
- **Private files:** the database, logs and token are readable only by your user account. The token is never written to the log.
- **What leaves your Mac:** your messages go to the AI model on OpenRouter (free providers may log prompts; check your OpenRouter privacy settings), speech goes to Google (speech-to-text) and ElevenLabs (voice), and searches go to DuckDuckGo. Keep FileVault on, because the conversation history on disk is not encrypted.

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
│   ├── security.py        #   Sign-in, origin check, rate limits, browser security headers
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
