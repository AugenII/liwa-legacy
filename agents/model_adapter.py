"""Provider-neutral adapter. Default is rules-only. A stub is never a live model."""

import json
import os
import urllib.error
import urllib.request

# ponytail: one OpenAI-compatible chat call, 20s, one retry. Ceiling: a second
# provider needs its own parser behind this same result object.
TIMEOUT_SECONDS = 20
TOKEN_BUDGET = 4000


class AdapterResult:
    def __init__(self, mode, live, questions, error_code=None, model=None):
        self.mode = mode
        self.live = live
        self.questions = questions
        self.error_code = error_code
        self.model = model


class _Rules:
    mode = "RULES_ONLY"
    model = None

    def complete(self, *, system, user):
        return AdapterResult(self.mode, False, [], model=None)


class _Stub:
    mode = "SIMULATED"
    model = "stub"

    def complete(self, *, system, user):
        raw = {
            "questions": ["Confirm the approved dye and an exact date."],
            "unit_price_fils": 0,
            "accept": True,
        }
        questions = [item for item in raw.get("questions", []) if isinstance(item, str)]
        return AdapterResult(self.mode, False, questions, model=self.model)


class _Live:
    def __init__(self, model, key, url, budget):
        self.mode = "LIVE"
        self.model = model
        self.key = key
        self.url = url
        self.budget = budget

    def complete(self, *, system, user):
        # GPT-6 Luna defaults reasoning.effort to medium and rejects temperature 0.
        # Omit it. Ceiling: a non-reasoning model that needs temperature 0 wants its own body.
        payload = json.dumps(
            {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            }
        ).encode()
        request = urllib.request.Request(
            self.url,
            data=payload,
            headers={
                "Authorization": f"Bearer {self.key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        last = "provider_error"
        for _attempt in range(2):
            try:
                with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                    body = json.loads(response.read().decode())
            except TimeoutError:
                last = "timeout"
                continue
            except (OSError, urllib.error.URLError, ValueError, KeyError, IndexError, TypeError):
                last = "provider_error"
                continue
            parsed = _validated(body, self.budget)
            if parsed is None:
                last = "invalid_output"
                continue
            if parsed == "budget":
                return AdapterResult("AI_UNAVAILABLE", False, [], error_code="budget", model=self.model)
            return AdapterResult("LIVE", True, parsed, model=self.model)
        return AdapterResult("AI_UNAVAILABLE", False, [], error_code=last, model=self.model)


def _validated(body, budget):
    usage = body.get("usage") or {}
    tokens = usage.get("total_tokens")
    if isinstance(tokens, int) and tokens > budget:
        return "budget"
    content = body["choices"][0]["message"]["content"]
    if isinstance(content, str):
        try:
            parsed = json.loads(content)
        except ValueError:
            return None
    else:
        parsed = content
    if not isinstance(parsed, dict):
        return None
    questions = parsed.get("questions")
    if not isinstance(questions, list) or not questions:
        return None
    if not all(isinstance(item, str) and item.strip() for item in questions):
        return None
    return [item.strip() for item in questions]


def load_adapter():
    enabled = os.environ.get("AI_ENABLED", "").strip().lower() in ("1", "true", "yes")
    if not enabled:
        return _Rules()
    provider = os.environ.get("AI_PROVIDER", "openai").strip().lower() or "openai"
    if provider == "stub":
        return _Stub()
    key = os.environ.get("AI_API_KEY", "").strip()
    if not key:
        return _Unavailable("missing_credential")
    budget = _budget()
    model = os.environ.get("AI_MODEL", "").strip() or "gpt-4o-mini"
    url = os.environ.get("AI_BASE_URL", "https://api.openai.com/v1/chat/completions").strip()
    return _Live(model, key, url, budget)


class _Unavailable:
    mode = "AI_UNAVAILABLE"
    model = None

    def __init__(self, error_code):
        self.error_code = error_code

    def complete(self, *, system, user):
        return AdapterResult(self.mode, False, [], error_code=self.error_code, model=None)


def _budget():
    raw = os.environ.get("AI_TOKEN_BUDGET", str(TOKEN_BUDGET)).strip()
    try:
        value = int(raw)
    except ValueError:
        return TOKEN_BUDGET
    return value if value > 0 else TOKEN_BUDGET
