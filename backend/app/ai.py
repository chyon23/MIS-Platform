"""Constrained AI on Claude. Rules (AI_AGENT_ARCHITECTURE.md):
- Off unless the server enables it (AI_ENABLED) AND the company's admin turns it on.
- Mode 'aggregates': only column names, KPI names, branch codes/names and already-computed totals are sent.
  Mode 'content' adds one thing: the report reader may send a sender's own message or photo (their report).
  Uploaded file rows are never sent.
- AI never produces a number that reaches a report: summaries are checked number by number, KPI answers are
  computed by code after the model only picks which KPI, date and branch the question means.
- AI output is a proposal (mapping hints, a draft summary) that a person accepts; nothing is changed by AI.
- Every call is audited (purpose, model, tokens, a hash of what was sent) and capped per company per day and month.
"""
import base64
import hashlib
import json
import os
import re
from decimal import Decimal, InvalidOperation

import anthropic
from fastapi import HTTPException

from . import audit
from .db import tx

# Sonnet: reading a memo or a message does not need the largest model, and costs about half per token; set
# AI_MODEL=claude-opus-5-6 for harder handwriting, or claude-haiku-5-5 for the lowest cost (measure accuracy first)
MODEL = os.environ.get("AI_MODEL", "claude-sonnet-5-6")
DAILY_LIMIT = int(os.environ.get("AI_DAILY_LIMIT", "200"))
MONTHLY_LIMIT = int(os.environ.get("AI_MONTHLY_LIMIT", "3000"))  # calls per company per calendar month (Dhaka)
_client: anthropic.Anthropic | None = None


class AiFailed(RuntimeError):
    pass


def server_enabled() -> bool:
    return os.environ.get("AI_ENABLED", "").lower() in ("1", "true", "yes")


def tenant_mode(cur) -> str:
    cur.execute("SELECT ai_mode FROM tenant_settings")
    row = cur.fetchone()
    return row["ai_mode"] if row else "off"


MODES = ("off", "aggregates", "content")  # each mode allows everything the one before it does


def require_ai(cur, mode: str = "aggregates") -> None:
    if not server_enabled():
        raise HTTPException(503, "AI is not enabled on this server")
    if MODES.index(tenant_mode(cur)) < MODES.index(mode):
        raise HTTPException(403, "This AI feature is turned off for this company; an admin can turn it on in Setup")
    day, month = usage(cur)
    if day >= DAILY_LIMIT:
        raise HTTPException(429, "Daily AI limit reached for this company")
    if month >= MONTHLY_LIMIT:
        raise HTTPException(429, "Monthly AI limit reached for this company")


def usage(cur) -> tuple[int, int]:
    """AI calls in the last 24 hours, and this calendar month (Bangladesh time)."""
    cur.execute("""WITH m AS (SELECT date_trunc('month', now() AT TIME ZONE 'Asia/Dhaka') AT TIME ZONE 'Asia/Dhaka' AS start)
                   SELECT count(*) FILTER (WHERE created_at > now() - interval '1 day') AS day,
                          count(*) FILTER (WHERE created_at >= m.start) AS month
                     FROM audit_log, m WHERE action = 'ai.call'
                      AND created_at >= least(m.start, now() - interval '1 day')""")
    r = cur.fetchone()
    return r["day"], r["month"]


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic()  # ANTHROPIC_API_KEY (or an `ant auth login` profile) from the environment
    return _client


def _call(tenant_id, actor_id, purpose: str, system: str, text: str, max_tokens: int, output_config: dict,
          images: list[tuple[str, bytes]] = ()):
    content = [{"type": "image", "source": {"type": "base64", "media_type": mt, "data": base64.b64encode(b).decode()}}
               for mt, b in images] + [{"type": "text", "text": text}]
    try:
        resp = client().beta.messages.create(
            model=MODEL, max_tokens=max_tokens, system=system,
            messages=[{"role": "user", "content": content}],
            output_config=output_config,
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",  # a refusal is retried on a fallback model
        )
    except anthropic.APIConnectionError as e:
        raise AiFailed(f"AI service not reachable: {e}") from e
    except anthropic.RateLimitError as e:
        raise AiFailed("AI service is busy; try again shortly") from e
    except anthropic.AuthenticationError as e:
        raise AiFailed("AI is not set up on this server (Anthropic API key missing or invalid)") from e
    except anthropic.APIStatusError as e:
        raise AiFailed(f"AI service error {e.status_code}") from e
    except anthropic.AnthropicError as e:
        raise AiFailed(f"AI is not set up on this server: {str(e)[:150]}") from e
    except TypeError as e:  # the SDK raises TypeError when no credentials are configured at all
        if "authentication method" not in str(e):
            raise
        raise AiFailed("AI is not set up on this server (no Anthropic API key)") from e
    with tx(tenant_id, actor_id) as cur:  # its own transaction: the call counts against the daily limit even if
        audit.record(cur, tenant_id, actor_id, "ai.call", f"ai:{purpose}", {  # the caller then fails
            "model": resp.model, "stop_reason": resp.stop_reason, "input_tokens": resp.usage.input_tokens,
            "output_tokens": resp.usage.output_tokens, "sent_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "sent_chars": len(text), "images": [hashlib.sha256(b).hexdigest() for _, b in images]})
    if resp.stop_reason != "end_turn":  # refusal, max_tokens, schema_enforcement_failed: nothing usable
        raise AiFailed(f"AI gave no usable answer ({resp.stop_reason})")
    return next((b.text for b in reversed(resp.content) if b.type == "text"), "")


def ask_json(tenant_id, actor_id, purpose: str, system: str, text: str, schema: dict,
             images: list[tuple[str, bytes]] = (), max_tokens: int = 2000) -> dict:
    out = _call(tenant_id, actor_id, purpose, system, text, max_tokens,
                {"effort": "low", "format": {"type": "json_schema", "schema": schema}}, images)
    try:
        return json.loads(out)
    except json.JSONDecodeError as e:
        raise AiFailed("AI answer was not valid JSON") from e


def ask_text(tenant_id, actor_id, purpose: str, system: str, text: str) -> str:
    return _call(tenant_id, actor_id, purpose, system, text, 4000, {"effort": "medium"}).strip()


# ---------- number check for drafted text ----------

BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _norm(token: str) -> str | None:
    try:
        return format(Decimal(token.replace(",", "")).normalize(), "f")
    except InvalidOperation:
        return None


def numbers_in(text: str) -> set[str]:
    return {n for n in (_norm(t) for t in _NUMBER.findall(text.translate(BN_DIGITS))) if n is not None}


_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def unverified_numbers(draft: str, facts: str) -> set[str]:
    """Numbers in the draft that do not appear in the facts it was given. Empty set = every figure checks out.
    Dates are compared whole, so the 12 in 2026-12-10 cannot vouch for an invented "12%"."""
    draft, facts = draft.translate(BN_DIGITS), facts.translate(BN_DIGITS)
    bad_dates = set(_DATE.findall(draft)) - set(_DATE.findall(facts))
    return bad_dates | (numbers_in(_DATE.sub(" ", draft)) - numbers_in(_DATE.sub(" ", facts)))
