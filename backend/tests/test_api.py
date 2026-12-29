"""API smoke and validation tests with mocked external providers."""

import os
from unittest.mock import patch

os.environ["APP_ENV"] = "test"
os.environ["ALLOWED_ORIGINS"] = "https://aurelia.vercel.app"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

client = TestClient(app)


def test_health_ok_when_db_ping_succeeds():
    with patch("app.main.check_db_health", return_value={"ok": True, "latency_ms": 12.3}):
        resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["checks"]["mongodb"]["ok"] is True


def test_health_503_when_db_ping_fails():
    with patch("app.main.check_db_health", return_value={"ok": False, "error": "Database unreachable"}):
        resp = client.get("/health")
    assert resp.status_code == 503
    assert resp.json()["status"] == "degraded"


def test_voicebot_rejects_invalid_session_id():
    resp = client.post(
        "/voicebot",
        data={"session_id": "bad id!"},
        files={"file": ("audio.webm", b"fakebytes", "audio/webm")},
    )
    assert resp.status_code == 400


def test_voicebot_rejects_unsupported_mime():
    resp = client.post(
        "/voicebot",
        data={"session_id": "sess_12345678"},
        files={"file": ("doc.pdf", b"%PDF-1.4", "application/pdf")},
    )
    assert resp.status_code == 400


def test_voicebot_rejects_empty_audio():
    resp = client.post(
        "/voicebot",
        data={"session_id": "sess_12345678"},
        files={"file": ("audio.webm", b"", "audio/webm")},
    )
    assert resp.status_code == 400


def test_voicebot_handles_empty_transcript_without_calling_agent():
    with (
        patch("app.main.transcribe_audio_bytes", return_value=("", "en")),
        patch("app.main.execute_agent") as mock_agent,
    ):
        resp = client.post(
            "/voicebot",
            data={"session_id": "sess_12345678"},
            files={"file": ("audio.ogg", b"oggdata", "audio/ogg;codecs=opus")},
        )
    assert resp.status_code == 200
    assert resp.json()["empty_transcript"] is True
    mock_agent.assert_not_called()


def test_voicebot_falls_back_when_tts_unavailable():
    with (
        patch("app.main.transcribe_audio_bytes", return_value=("What time is breakfast?", "en")),
        patch("app.main.execute_agent", return_value="Breakfast is served from **7:00 AM to 10:30 AM**."),
        patch("app.main.synthesize_speech_base64", return_value=(None, True)),
    ):
        resp = client.post(
            "/voicebot",
            data={"session_id": "sess_12345678", "voice_enabled": "true"},
            files={"file": ("audio.webm", b"webmdata", "audio/webm")},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["tts_fallback"] is True
    assert body["audio_base64"] is None
    assert "7:00 AM" in body["agent_response"]
    assert "output_audio_path" not in body


def test_cors_allows_configured_origin_and_blocks_unknown():
    allowed = client.options(
        "/health",
        headers={
            "Origin": "https://aurelia.vercel.app",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.headers.get("access-control-allow-origin") == "https://aurelia.vercel.app"

    blocked = client.options(
        "/health",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert blocked.headers.get("access-control-allow-origin") is None
