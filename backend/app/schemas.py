"""Pydantic request and response schemas for the FastAPI backend."""

from pydantic import BaseModel, Field


class DependencyStatus(BaseModel):
    ok: bool
    latency_ms: float | None = None
    error: str | None = None


class HealthChecks(BaseModel):
    mongodb: DependencyStatus
    groq_configured: bool
    deepgram_configured: bool
    elevenlabs_configured: bool


class HealthResponse(BaseModel):
    status: str
    hotel: str
    env: str
    checks: HealthChecks


class VoicebotResponse(BaseModel):
    session_id: str
    transcript: str
    display_text: str
    agent_response: str = Field(description="TTS-friendly plain text response.")
    audio_base64: str | None = None
    detected_language: str | None = None
    tts_fallback: bool = False
    empty_transcript: bool = False
