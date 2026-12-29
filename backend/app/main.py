"""FastAPI entrypoint for The Aurelia Grand AI Hotel Receptionist backend."""

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.agent import execute_agent, reset_agent, validate_session_id
from app.audio import (
    normalize_audio_mime,
    synthesize_speech_base64,
    transcribe_audio_bytes,
)
from app.config import REPO_ROOT, get_settings
from app.db import check_db_health, close_clients
from app.formatting import format_agent_response
from app.schemas import DependencyStatus, HealthChecks, HealthResponse, VoicebotResponse

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)
logger = logging.getLogger("aurelia.api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Startup validation and clean resource shutdown."""
    settings = get_settings()
    missing = settings.missing_core_secrets()
    if missing and not settings.is_test:
        logger.warning(
            "Missing core environment variables: %s. Endpoints requiring them will return errors until configured.",
            ", ".join(missing),
        )
    logger.info(
        "%s API starting (env=%s, origins=%s, checkpointer=%s)",
        settings.hotel_name,
        settings.app_env,
        settings.cors_origins,
        settings.checkpointer_backend,
    )
    yield
    reset_agent()
    close_clients()
    logger.info("Backend shut down cleanly.")


settings = get_settings()

app = FastAPI(
    title=f"{settings.hotel_name} — AI Receptionist API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Admin-Passcode"],
)


@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health_check():
    """Verify API readiness and live MongoDB connectivity."""
    cfg = get_settings()
    db_result = await run_in_threadpool(check_db_health)
    overall_ok = bool(db_result.get("ok"))

    payload = HealthResponse(
        status="ok" if overall_ok else "degraded",
        hotel=cfg.hotel_name,
        env=cfg.app_env,
        checks=HealthChecks(
            mongodb=DependencyStatus(**db_result),
            groq_configured=bool(cfg.groq_api_key),
            deepgram_configured=bool(cfg.deepgram_api_key),
            elevenlabs_configured=bool(cfg.elevenlabs_api_key),
        ),
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK if overall_ok else status.HTTP_503_SERVICE_UNAVAILABLE,
        content=payload.model_dump(),
    )


@app.post("/voicebot", response_model=VoicebotResponse, tags=["Concierge"])
async def voicebot(
    file: UploadFile = File(...),
    session_id: str = Form(...),
    language: str = Form("auto"),
    voice_enabled: bool = Form(True),
):
    """Process a voice query fully in memory: Deepgram STT -> LangGraph Agent -> ElevenLabs TTS."""
    start_time = time.perf_counter()
    cfg = get_settings()

    # 1. Validate session_id
    try:
        safe_session_id = validate_session_id(session_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    # 2. Validate MIME type & read audio bytes strictly in memory
    mime_type = normalize_audio_mime(file.content_type, file.filename)
    if not mime_type:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported audio format. Please send WebM, MP4/M4A, OGG, WAV, MP3, or FLAC.",
        )

    audio_bytes = await file.read(cfg.max_audio_upload_bytes + 1)
    if not audio_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded audio file is empty.",
        )
    if len(audio_bytes) > cfg.max_audio_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Audio upload exceeds the {cfg.max_audio_upload_mb} MB limit.",
        )

    # 3. Speech-to-Text (Deepgram, in-memory)
    try:
        transcript, detected_language = await run_in_threadpool(
            transcribe_audio_bytes,
            audio_bytes,
            mime_type,
            language,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("Deepgram STT failed")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Speech transcription failed. Please try speaking again.",
        ) from exc

    if not transcript:
        logger.info("Empty transcript received (session=%s, elapsed=%.2fs)", safe_session_id, time.perf_counter() - start_time)
        retry_msg = "I couldn't hear that clearly. Please tap the microphone and try again."
        return VoicebotResponse(
            session_id=safe_session_id,
            transcript="",
            display_text=retry_msg,
            agent_response=retry_msg,
            audio_base64=None,
            detected_language=detected_language,
            tts_fallback=False,
            empty_transcript=True,
        )

    # 4. Agent Reasoning (LangGraph + Groq + Read-Only Public MongoDB Toolkit)
    effective_lang = language if language not in ("", "auto") else (detected_language or "auto")
    try:
        raw_reply = await run_in_threadpool(
            execute_agent,
            safe_session_id,
            transcript,
            effective_lang,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("Agent execution failed")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The receptionist is temporarily unable to check hotel records. Please try again.",
        ) from exc

    display_text, speech_text = format_agent_response(raw_reply)

    # 5. Text-to-Speech (ElevenLabs, in-memory; graceful fallback flag on error/quota)
    audio_base64: str | None = None
    tts_fallback = False
    if voice_enabled:
        audio_base64, tts_fallback = await run_in_threadpool(
            synthesize_speech_base64,
            speech_text,
        )

    elapsed = time.perf_counter() - start_time
    logger.info(
        "Voice turn complete (session=%s, mime=%s, lang=%s, voice=%s, fallback=%s, elapsed=%.2fs)",
        safe_session_id,
        mime_type,
        detected_language,
        voice_enabled,
        tts_fallback,
        elapsed,
    )

    return VoicebotResponse(
        session_id=safe_session_id,
        transcript=transcript,
        display_text=display_text,
        agent_response=speech_text,
        audio_base64=audio_base64,
        detected_language=detected_language,
        tts_fallback=tts_fallback,
        empty_transcript=False,
    )


# Optional single-server static frontend hosting (disabled by default when using Vercel)
if settings.serve_frontend:
    frontend_dir = REPO_ROOT / "frontend"
    if frontend_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")
