# The Aurelia Grand, Bengaluru — AI Hotel Receptionist

A voice-enabled AI hotel receptionist built with **FastAPI**, **Deepgram (`nova-2`)**, **Groq (`openai/gpt-oss-20b`)**, **LangGraph**, **MongoDB Atlas**, and **ElevenLabs (`eleven_multilingual_v2`)**.

## Architecture

```text
Browser (Vanilla JS / Vercel)
   │  POST /voicebot (in-memory audio + session_id)
   ▼
FastAPI Backend (OCI Always Free Docker + HTTPS)
   ├── Deepgram STT (nova-2, raw bytes in memory — no pydub/ffmpeg)
   ├── LangGraph Agent (ChatGroq + InMemorySaver / MongoDBSaver)
   │       └── MongoDBDatabaseToolkit (read-only user, public collections only)
   └── ElevenLabs TTS (eleven_multilingual_v2 -> base64 MP3 in memory)
           └── Graceful fallback to browser window.speechSynthesis on error/quota
```

> **Security & PII Boundary:** Free-form LLM database queries run through a dedicated read-only MongoDB user (`MONGODB_READONLY_URI`) restricted via `include_collections` to public catalog collections only (`rooms`, `services`, `hotel_info`, `menu_items`). No audio files are written to disk.

## Project Structure

```text
hotel-receptionist/
├── backend/
│   ├── app/
│   │   ├── config.py        # Pydantic BaseSettings (.env loader)
│   │   ├── db.py            # Read-only & app-scoped MongoDB clients + health ping
│   │   ├── audio.py         # In-memory Deepgram STT + ElevenLabs TTS
│   │   ├── agent.py         # LangGraph ReAct agent + checkpointer + PII boundary
│   │   ├── formatting.py    # Markdown-to-speech sanitizer
│   │   ├── schemas.py       # Pydantic API models
│   │   └── main.py          # FastAPI app (/health, /voicebot)
│   ├── tests/               # pytest unit & API validation tests
│   ├── requirements.txt     # Dependencies (target: Python 3.12)
│   ├── Dockerfile           # python:3.12-slim production image
│   └── Procfile             # PaaS startup command
├── frontend/
│   ├── index.html
│   ├── app.js               # Per-client session_id, MediaRecorder, TTS fallback
│   ├── styles.css
│   ├── config.js            # Local defaults; overwritten on Vercel builds
│   ├── scripts/build-config.js
│   └── vercel.json          # Build command + security headers
├── .env.example
├── .gitignore
└── render.yaml              # Optional backup Render deployment manifest
```

## Local Setup (Windows 11, Python 3.12)

### 1. Install Python 3.12 (if not installed)

```powershell
winget install Python.Python.3.12
```

Verify:

```powershell
py -3.12 --version
```

### 2. Create Virtual Environment & Install Dependencies

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 3. Configure Environment Variables

Copy `.env.example` from the repo root to `.env` (or `backend/.env`) and fill in:

- `MONGODB_URI` (app-scoped MongoDB Atlas user)
- `MONGODB_READONLY_URI` (read-only Atlas user for `MongoDBDatabaseToolkit`)
- `MONGODB_DB_NAME=hotel_receptionist`
- `GROQ_API_KEY`
- `DEEPGRAM_API_KEY`
- `ELEVENLABS_API_KEY`
- `ALLOWED_ORIGINS=http://localhost:8080,http://127.0.0.1:8080`

### 4. Run Backend & Frontend

Backend:

```powershell
cd backend
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Frontend (new terminal):

```powershell
cd frontend
python -m http.server 8080
```

Open `http://localhost:8080` in Chrome/Edge/Firefox and allow microphone access.

### 5. Run Tests

```powershell
cd backend
python -m pytest tests/ -v
```

## Deployment Overview (Zero-Cost Stack)

- **Database:** MongoDB Atlas M0 Free Tier (`hotel_receptionist` DB, separate read-only + app users)
- **Backend:** Oracle Cloud Infrastructure (OCI Always Free) VM running `backend/Dockerfile` behind Caddy/Nginx HTTPS (backup `render.yaml` also included)
- **Frontend:** Vercel with Root Directory set to `frontend` and env var `API_BASE_URL=https://<your-oci-api-domain>` (automatically generates `frontend/config.js` at build time)

## Roadmap

- **Phase 1 (Complete):** Structure refactor, in-memory Deepgram v5+/ElevenLabs pipeline, session checkpointing, `/health`, tests, Docker/Vercel configs.
- **Phase 2 (Next):** MongoDB Atlas M0 setup, 6-collection schema (`rooms`, `bookings`, `services`, `hotel_info`, `menu_items`, `service_requests`), and idempotent `backend/seed_db.py`.
- **Phase 3 (Planned):** `POST /chat` text+voice concierge, split-panel hospitality explorer UI, Pydantic-validated transactional tools (`lookup_booking`, `check_room_availability`, `create_booking`, `cancel_booking`, `create_service_request`), multilingual controls, and passcode-protected `/admin` dashboard.
