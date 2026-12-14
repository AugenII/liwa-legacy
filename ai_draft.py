"""One optional draft call. No key, no socket, fixed sentence."""

import json
import os
import urllib.request

INQUIRY_SYSTEM = (
    "You draft one short sentence a visitor can edit. "
    "You do not set a price, a quantity, a date, or an acceptance. "
    "You do not say the item is reserved, paid, or accepted. "
    "Return only the sentence."
)
BANNED_INQUIRY = ("aed", "fils", "dirham", "paid", "reserved", "accepted")


def draft_text(system, facts, fallback, required_bits, banned_phrases):
    key = os.environ.get("AI_API_KEY", "").strip()
    if not key:
        return fallback
    url = os.environ.get("AI_BASE_URL", "https://api.openai.com/v1/chat/completions")
    model = os.environ.get("AI_MODEL", "gpt-4o-mini")
    payload = json.dumps(
        {
            "model": model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": facts},
            ],
        }
    ).encode()
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as response:
            body = json.loads(response.read().decode())
        text = body["choices"][0]["message"]["content"].strip()
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        return fallback
    if len(text) > 400:
        text = text[:400].strip()
    lowered = text.lower()
    if any(phrase in lowered for phrase in banned_phrases):
        return fallback
    if any(bit not in text for bit in required_bits):
        return fallback
    return text
