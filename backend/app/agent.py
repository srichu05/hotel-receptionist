"""LangGraph AI Hotel Receptionist agent with read-only public MongoDB scope & memory."""

import logging
import re
from typing import Any

from langchain.agents import create_agent
from langchain_core.messages import AIMessage
from langchain_groq import ChatGroq
from langchain_mongodb.agent_toolkit import MONGODB_AGENT_SYSTEM_PROMPT
from langchain_mongodb.agent_toolkit.database import MongoDBDatabase
from langchain_mongodb.agent_toolkit.toolkit import MongoDBDatabaseToolkit
from langgraph.checkpoint.memory import InMemorySaver

from app.config import get_settings
from app.db import get_readonly_uri, get_rw_client

logger = logging.getLogger(__name__)

SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,128}$")

_agent_executor: Any | None = None
_mongodb_checkpointer_ctx: Any | None = None


def validate_session_id(session_id: str) -> str:
    """Validate and return a safe per-client thread ID for LangGraph checkpointing."""
    cleaned = (session_id or "").strip()
    if not SESSION_ID_PATTERN.match(cleaned):
        raise ValueError(
            "Invalid session_id. Must be 8-128 characters matching [A-Za-z0-9_-]."
        )
    return cleaned


def _build_system_prompt() -> str:
    settings = get_settings()
    base_db_prompt = MONGODB_AGENT_SYSTEM_PROMPT.format(top_k=5)
    public_list = ", ".join(settings.public_collections)

    return (
        f"You are the warm, polished AI Concierge & Receptionist for "
        f"{settings.hotel_name} (timezone: {settings.hotel_timezone}, "
        f"currency: {settings.hotel_currency} / {settings.hotel_currency_symbol}).\n\n"
        "Communication Guidelines:\n"
        "- Reply in 1 to 4 concise, natural sentences suitable for voice playback.\n"
        "- Quote prices in Indian Rupees (₹).\n"
        "- Never mention database names, collection names, MongoDB queries, ObjectIds, or internal tools.\n"
        "- Only use information returned by your tools; never invent prices, rooms, hours, or availability.\n"
        "- You have read-only access strictly to public hotel catalog collections "
        f"({public_list}). You CANNOT browse other guests' bookings or personal details.\n"
        "- If a guest asks to look up, create, or cancel a booking or submit a service request, "
        "politely note that live booking tools are handled through validated concierge actions "
        "or offer to share room types, rates, and hotel contact details.\n"
        "- If a preferred language hint is provided, respond naturally in that language.\n\n"
        f"Database Query Rules:\n{base_db_prompt}"
    )


def _build_checkpointer() -> Any:
    """Create the configured LangGraph checkpointer (`memory` or `mongodb`)."""
    global _mongodb_checkpointer_ctx
    settings = get_settings()
    backend = settings.checkpointer_backend.strip().lower()

    if backend == "mongodb":
        try:
            from langgraph.checkpoint.mongodb import MongoDBSaver

            client = get_rw_client()
            logger.info("Using MongoDBSaver checkpointer on db='%s'.", settings.mongodb_db_name)
            return MongoDBSaver(client, db_name=settings.mongodb_db_name)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Could not initialize MongoDBSaver (%s); falling back to InMemorySaver.",
                exc,
            )

    logger.info("Using InMemorySaver checkpointer for session memory.")
    return InMemorySaver()


def get_agent() -> Any:
    """Lazily initialize and cache the LangGraph agent with hard PII boundary."""
    global _agent_executor
    if _agent_executor is not None:
        return _agent_executor

    settings = get_settings()
    if not settings.groq_api_key:
        raise ValueError("GROQ_API_KEY environment variable is not set.")

    readonly_uri = get_readonly_uri()

    # Hard PII boundary: only expose public catalog collections to MongoDBDatabaseToolkit.
    # Sensitive collections (`bookings`, `service_requests`) are excluded here and will only
    # be accessed via Pydantic-validated tools in Phase 3.
    db = MongoDBDatabase.from_connection_string(
        connection_string=readonly_uri,
        database=settings.mongodb_db_name,
        include_collections=list(settings.public_collections),
    )

    llm = ChatGroq(
        api_key=settings.groq_api_key,
        model=settings.groq_model,
        temperature=0,
    )

    toolkit = MongoDBDatabaseToolkit(db=db, llm=llm)
    tools = toolkit.get_tools()

    checkpointer = _build_checkpointer()

    _agent_executor = create_agent(
        model=llm,
        tools=tools,
        system_prompt=_build_system_prompt(),
        checkpointer=checkpointer,
    )
    logger.info(
        "Agent initialized (model=%s, collections=%s, checkpointer=%s).",
        settings.groq_model,
        list(settings.public_collections),
        settings.checkpointer_backend,
    )
    return _agent_executor


def _extract_message_text(content: Any) -> str:
    """Normalize LangChain AIMessage content (str or content-block list) to plain text."""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        return " ".join(p.strip() for p in parts if p and p.strip()).strip()
    return ""


def execute_agent(thread_id: str, user_input: str, language: str = "auto") -> str:
    """Run the receptionist agent with per-session checkpointed memory."""
    safe_thread_id = validate_session_id(thread_id)
    cleaned_input = (user_input or "").strip()
    if not cleaned_input:
        return "I didn't catch a message. How may I assist you today?"

    prompt_input = cleaned_input
    normalized_lang = (language or "auto").strip().lower()
    if normalized_lang not in ("", "auto"):
        prompt_input = f"[Respond in language code: {normalized_lang}]\n{cleaned_input}"

    agent = get_agent()
    config = {"configurable": {"thread_id": safe_thread_id}}
    result = agent.invoke(
        {"messages": [("user", prompt_input)]},
        config=config,
    )

    messages = result.get("messages", []) if isinstance(result, dict) else []
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and not getattr(msg, "tool_calls", None):
            text = _extract_message_text(msg.content)
            if text:
                return text

    return "I'm sorry, I couldn't find an answer to that right now. Please try rephrasing or contact our front desk."


def reset_agent() -> None:
    """Reset cached agent singleton (used by tests or clean shutdown)."""
    global _agent_executor, _mongodb_checkpointer_ctx
    _agent_executor = None
    _mongodb_checkpointer_ctx = None
