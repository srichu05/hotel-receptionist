"""Utilities to convert raw LLM responses into display text and TTS-friendly speech."""

import re


def _table_rows_to_sentences(table_rows: list[list[str]]) -> list[str]:
    """Convert parsed markdown table rows into natural spoken sentences."""
    if len(table_rows) < 2:
        return [", ".join(row) for row in table_rows]

    headers = table_rows[0]
    sentences: list[str] = []
    for row in table_rows[1:]:
        pairs = [
            f"{headers[i]} is {row[i]}"
            for i in range(min(len(headers), len(row)))
        ]
        if pairs:
            sentences.append(", ".join(pairs) + ".")
    return sentences


def format_agent_response(raw_response: str) -> tuple[str, str]:
    """Return `(display_text, speech_text)` sanitized from raw LLM markdown output."""
    if not raw_response:
        return "", ""

    text = raw_response.strip()

    # Strip fenced code blocks (keep inner text if plain, drop backticks/lang tag)
    text = re.sub(r"```[a-zA-Z0-9_-]*\n?(.*?)```", r"\1", text, flags=re.DOTALL)
    # Strip inline code ticks
    text = re.sub(r"`([^`]+)`", r"\1", text)
    # Convert markdown links [label](url) -> label
    text = re.sub(r"\[([^\]]+)\]\((?:https?://|mailto:)[^)]+\)", r"\1", text)

    display_text = text.strip()

    # --- Build natural speech text ---
    speech = display_text
    # Remove heading markers and bold/italic emphasis
    speech = re.sub(r"^\s{0,3}#{1,6}\s+", "", speech, flags=re.MULTILINE)
    speech = re.sub(r"\*\*(.*?)\*\*", r"\1", speech)
    speech = re.sub(r"__(.*?)__", r"\1", speech)
    speech = re.sub(r"\*(.*?)\*", r"\1", speech)
    speech = re.sub(r"_(.*?)_", r"\1", speech)

    table_rows: list[list[str]] = []
    non_table_lines: list[str] = []

    for line in speech.splitlines():
        stripped = line.strip()
        # Skip markdown table divider rows like | --- | :---: |
        if re.match(r"^\|?[\s:\-]+\|[\s:\-|]*$", stripped):
            continue
        if "|" in stripped:
            cells = [c.strip() for c in stripped.split("|") if c.strip()]
            if len(cells) >= 2:
                table_rows.append(cells)
                continue
        # Remove leading list markers for smoother TTS cadence
        cleaned_line = re.sub(r"^\s*[-*•]\s+", "", stripped)
        if cleaned_line:
            non_table_lines.append(cleaned_line)

    parts = non_table_lines + _table_rows_to_sentences(table_rows)
    speech_text = " ".join(" ".join(parts).split()).strip()
    # Replace INR symbol for more natural TTS pronunciation across voices
    speech_text = re.sub(r"₹\s*(\d[\d,]*)", r"\1 rupees", speech_text)

    return display_text, speech_text
