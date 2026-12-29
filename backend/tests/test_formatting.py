"""Unit tests for markdown-to-speech response formatting."""

from app.formatting import format_agent_response


def test_empty_response():
    assert format_agent_response("") == ("", "")
    assert format_agent_response("   ") == ("", "")


def test_strips_markdown_emphasis_and_converts_inr():
    raw = "**Deluxe Room** is available at **₹8,500** per night."
    display, speech = format_agent_response(raw)
    assert "Deluxe Room" in display
    assert "**" not in speech
    assert "8,500 rupees" in speech


def test_converts_markdown_table_to_sentences():
    raw = (
        "Here are our rooms:\n"
        "| Room | Price |\n"
        "| --- | --- |\n"
        "| Deluxe | ₹8,500 |\n"
        "| Suite | ₹15,000 |"
    )
    _display, speech = format_agent_response(raw)
    assert "Room is Deluxe, Price is 8,500 rupees." in speech
    assert "Room is Suite, Price is 15,000 rupees." in speech
    assert "|" not in speech


def test_strips_links_and_inline_code():
    raw = "See [Policies](https://example.com) and quote `BK-2026-1001`."
    display, speech = format_agent_response(raw)
    assert "Policies" in display and "https://" not in display
    assert "`" not in speech
    assert "BK-2026-1001" in speech
