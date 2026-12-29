"""In-memory Deepgram STT and ElevenLabs TTS service wrappers (no disk I/O, no pydub)."""

import base64
import io
import logging
from pathlib import Path
from typing import Any

from deepgram import DeepgramClient
from elevenlabs import ElevenLabs

from app.config import get_settings

logger = logging.getLogger(__name__)

# Normalized MIME types accepted directly by Deepgram prerecorded REST API
ALLOWED_AUDIO_MIME_TYPES: dict[str, str] = {
    "audio/webm": "audio/webm",
    "video/webm": "audio/webm",
    "audio/mp4": "audio/mp4",
    "audio/x-m4a": "audio/mp4",
    "audio/m4a": "audio/mp4",
    "audio/aac": "audio/aac",
    "audio/ogg": "audio/ogg",
    "application/ogg": "audio/ogg",
    "audio/opus": "audio/ogg",
    "audio/wav": "audio/wav",
    "audio/x-wav": "audio/wav",
    "audio/wave": "audio/wav",
    "audio/mpeg": "audio/mpeg",
    "audio/mp3": "audio/mpeg",
    "audio/flac": "audio/flac",
}

EXTENSION_MIME_FALLBACK: dict[str, str] = {
    ".webm": "audio/webm",
    ".mp4": "audio/mp4",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".flac": "audio/flac",
}

_deepgram_client: DeepgramClient | None = None
_elevenlabs_client: ElevenLabs | None = None


def normalize_audio_mime(content_type: str | None, filename: str | None) -> str | None:
    """Validate and normalize an incoming audio MIME type (strips codec params)."""
    if content_type:
        base_mime = content_type.split(";", 1)[0].strip().lower()
        if base_mime in ALLOWED_AUDIO_MIME_TYPES:
            return ALLOWED_AUDIO_MIME_TYPES[base_mime]

    if filename:
        ext = Path(filename).suffix.lower()
        if ext in EXTENSION_MIME_FALLBACK:
            return EXTENSION_MIME_FALLBACK[ext]

    return None


def _get_deepgram_client() -> DeepgramClient:
    global _deepgram_client
    if _deepgram_client is None:
        settings = get_settings()
        if not settings.deepgram_api_key:
            raise ValueError("DEEPGRAM_API_KEY environment variable is not set.")
        _deepgram_client = DeepgramClient(api_key=settings.deepgram_api_key)
    return _deepgram_client


def _get_elevenlabs_client() -> ElevenLabs:
    global _elevenlabs_client
    if _elevenlabs_client is None:
        settings = get_settings()
        if not settings.elevenlabs_api_key:
            raise ValueError("ELEVENLABS_API_KEY environment variable is not set.")
        _elevenlabs_client = ElevenLabs(api_key=settings.elevenlabs_api_key)
    return _elevenlabs_client


def transcribe_audio_bytes(
    audio_bytes: bytes,
    mime_type: str,
    language: str = "auto",
) -> tuple[str, str | None]:
    """Transcribe raw audio bytes in memory via Deepgram SDK v5+.

    Returns `(transcript, detected_language)`.
    """
    settings = get_settings()
    client = _get_deepgram_client()

    kwargs: dict[str, Any] = {
        "request": audio_bytes,
        "model": settings.deepgram_model,
        "smart_format": True,
        "punctuate": True,
        "request_options": {
            "additional_headers": {"content-type": mime_type},
        },
    }

    normalized_lang = (language or "auto").strip().lower()
    if normalized_lang in ("", "auto"):
        kwargs["detect_language"] = True
    else:
        kwargs["language"] = normalized_lang

    response = client.listen.v1.media.transcribe_file(**kwargs)

    # Extract transcript and detected language cleanly from typed SDK response
    channels = response.results.channels if response and response.results else []
    if not channels or not channels[0].alternatives:
        return "", None

    channel = channels[0]
    transcript = (channel.alternatives[0].transcript or "").strip()
    detected_lang = getattr(channel, "detected_language", None) or (
        None if normalized_lang in ("", "auto") else normalized_lang
    )
    return transcript, detected_lang


def synthesize_speech_base64(text: str) -> tuple[str | None, bool]:
    """Convert text to MP3 bytes in memory via ElevenLabs and return base64.

    Returns `(audio_base64, tts_fallback)`.
    If ElevenLabs is unconfigured, quota-limited, or errors, returns `(None, True)`
    so the frontend can fall back gracefully to `window.speechSynthesis`.
    """
    settings = get_settings()
    if not text.strip():
        return None, False

    if not settings.elevenlabs_api_key:
        logger.warning("ELEVENLABS_API_KEY not configured; signaling browser TTS fallback.")
        return None, True

    try:
        client = _get_elevenlabs_client()
        audio_stream = client.text_to_speech.convert(
            text=text,
            voice_id=settings.elevenlabs_voice_id,
            model_id=settings.elevenlabs_model,
            output_format="mp3_44100_128",
        )
        buffer = io.BytesIO()
        for chunk in audio_stream:
            if chunk:
                buffer.write(chunk)
        audio_bytes = buffer.getvalue()
        if not audio_bytes:
            logger.warning("ElevenLabs returned empty audio stream; falling back.")
            return None, True
        return base64.b64encode(audio_bytes).decode("ascii"), False
    except Exception as exc:  # noqa: BLE001
        logger.warning("ElevenLabs TTS failed (%s); signaling browser TTS fallback.", exc)
        return None, True
