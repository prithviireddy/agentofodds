"""Shared JSON helpers for LLM adapters: the instruction appended to system prompts and a tolerant object parser."""
import json

JSON_INSTRUCTION = "\n\nRespond with one JSON object only, no prose, matching this JSON schema:\n"


def parse_json_object(content):
    """Return the parsed dict, or None when the content is not a JSON object (fenced ```json blocks are accepted)."""
    if not isinstance(content, str):
        return None
    text = content.strip()
    if text.startswith("```"):
        text = text.strip("`").strip()
        if text.lower().startswith("json"):
            text = text[4:].strip()
    try:
        data = json.loads(text)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None
