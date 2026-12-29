"""MongoDB client management with separate read-only and app-scoped connections."""

import logging
import time
from typing import Any

from pymongo import MongoClient
from pymongo.database import Database

from app.config import get_settings

logger = logging.getLogger(__name__)

_rw_client: MongoClient | None = None
_ro_client: MongoClient | None = None


def get_readonly_uri() -> str:
    """Return the read-only MongoDB URI used by MongoDBDatabaseToolkit.

    In production, MONGODB_READONLY_URI should always be set to a least-privilege
    user with the built-in `read` role on the hotel database.
    """
    settings = get_settings()
    if settings.mongodb_readonly_uri:
        return settings.mongodb_readonly_uri
    if settings.is_production:
        raise ValueError(
            "MONGODB_READONLY_URI must be configured in production to enforce "
            "read-only access for free-form LLM database queries."
        )
    if settings.mongodb_uri:
        logger.warning(
            "MONGODB_READONLY_URI is not set; falling back to MONGODB_URI for local development. "
            "Configure a dedicated read-only MongoDB user before deploying."
        )
        return settings.mongodb_uri
    raise ValueError("MONGODB_READONLY_URI (or MONGODB_URI in development) is not configured.")


def get_rw_client() -> MongoClient:
    """Return singleton PyMongo client for app-scoped reads and validated tool writes."""
    global _rw_client
    if _rw_client is None:
        settings = get_settings()
        if not settings.mongodb_uri:
            raise ValueError("MONGODB_URI environment variable is not set.")
        _rw_client = MongoClient(
            settings.mongodb_uri,
            appname="aurelia-hotel-receptionist-app",
            serverSelectionTimeoutMS=5000,
            connectTimeoutMS=5000,
            socketTimeoutMS=10000,
        )
    return _rw_client


def get_ro_client() -> MongoClient:
    """Return singleton read-only PyMongo client."""
    global _ro_client
    if _ro_client is None:
        uri = get_readonly_uri()
        _ro_client = MongoClient(
            uri,
            appname="aurelia-hotel-receptionist-ro",
            serverSelectionTimeoutMS=5000,
            connectTimeoutMS=5000,
            socketTimeoutMS=10000,
        )
    return _ro_client


def get_db() -> Database:
    """Return the app-scoped MongoDB database handle."""
    settings = get_settings()
    return get_rw_client()[settings.mongodb_db_name]


def check_db_health() -> dict[str, Any]:
    """Ping MongoDB and report status and latency in milliseconds."""
    start = time.perf_counter()
    try:
        client = get_rw_client()
        client.admin.command("ping")
        latency_ms = round((time.perf_counter() - start) * 1000, 1)
        return {"ok": True, "latency_ms": latency_ms}
    except Exception as exc:  # noqa: BLE001
        logger.warning("MongoDB health check failed: %s", exc)
        return {"ok": False, "error": "Database unreachable"}


def close_clients() -> None:
    """Close MongoDB client pools cleanly on application shutdown."""
    global _rw_client, _ro_client
    if _rw_client is not None:
        _rw_client.close()
        _rw_client = None
    if _ro_client is not None:
        _ro_client.close()
        _ro_client = None
