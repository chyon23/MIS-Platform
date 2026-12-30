"""WhatsApp distribution through Meta's WhatsApp Business Cloud API.

Business-initiated messages must use a template that Meta has approved. The template this sends needs:
  header: DOCUMENT;  body with two variables: {{1}} report name and date, {{2}} the report's one-line headline.
Without WHATSAPP_TOKEN, WHATSAPP_PHONE_NUMBER_ID and WHATSAPP_TEMPLATE it runs dry: prints instead of sending.
Meta charges per template message (see their pricing for Bangladesh); check before turning it on.
"""
import os
import re

import httpx

PHONE = re.compile(r"^\+[1-9]\d{7,14}$")  # E.164, e.g. +8801712345678


class WhatsAppError(RuntimeError):
    pass


def _cfg(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def configured() -> bool:
    return all(_cfg(n) for n in ("WHATSAPP_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_TEMPLATE"))


def send_document(to: list[str], filename: str, data: bytes, mime: str, params: list[str]) -> bool:
    """Send the file with the approved template to every number. True if sent, False in dry-run."""
    if not configured():
        print(f"[dry-run whatsapp] to={len(to)} number(s) file={ascii(filename)}")
        return False
    base = f"{_cfg('WHATSAPP_API_BASE', 'https://graph.facebook.com').rstrip('/')}/{_cfg('WHATSAPP_API_VERSION', 'v23.0')}"
    phone_id = _cfg("WHATSAPP_PHONE_NUMBER_ID")
    headers = {"Authorization": f"Bearer {_cfg('WHATSAPP_TOKEN')}"}
    with httpx.Client(timeout=60, headers=headers) as http:
        up = http.post(f"{base}/{phone_id}/media", data={"messaging_product": "whatsapp", "type": mime},
                       files={"file": (filename, data, mime)})
        if up.status_code >= 300:
            raise WhatsAppError(f"media upload failed ({up.status_code}): {up.text[:200]}")
        media_id = up.json()["id"]
        for number in to:
            r = http.post(f"{base}/{phone_id}/messages", json={
                "messaging_product": "whatsapp", "to": number.lstrip("+"), "type": "template",
                "template": {"name": _cfg("WHATSAPP_TEMPLATE"), "language": {"code": _cfg("WHATSAPP_LANG", "en")},
                             "components": [
                                 {"type": "header", "parameters": [{"type": "document",
                                                                    "document": {"id": media_id, "filename": filename}}]},
                                 {"type": "body", "parameters": [{"type": "text", "text": p[:1000]} for p in params]}]}})
            if r.status_code >= 300:
                raise WhatsAppError(f"message to {number[:6]}… failed ({r.status_code}): {r.text[:200]}")
    return True


def _base() -> str:
    return f"{_cfg('WHATSAPP_API_BASE', 'https://graph.facebook.com').rstrip('/')}/{_cfg('WHATSAPP_API_VERSION', 'v23.0')}"


def _headers() -> dict:
    return {"Authorization": f"Bearer {_cfg('WHATSAPP_TOKEN')}"}


def can_reply() -> bool:
    return bool(_cfg("WHATSAPP_TOKEN") and _cfg("WHATSAPP_PHONE_NUMBER_ID"))


def send_text(to: str, body: str) -> bool:
    """A plain reply. Free-form text is allowed within 24 hours of the person's own message, so this is only used
    to answer a message they sent. True if sent, False in dry-run."""
    if not can_reply():
        print(f"[dry-run whatsapp reply] to={to[:6]}… chars={len(body)}")
        return False
    r = httpx.post(f"{_base()}/{_cfg('WHATSAPP_PHONE_NUMBER_ID')}/messages", headers=_headers(), timeout=30,
                   json={"messaging_product": "whatsapp", "to": to.lstrip("+"), "type": "text",
                         "text": {"body": body[:4000]}})
    if r.status_code >= 300:
        raise WhatsAppError(f"reply to {to[:6]}… failed ({r.status_code}): {r.text[:200]}")
    return True


def download(media_id: str, limit: int) -> bytes:
    """A photo or voice note someone sent: Meta gives a short-lived URL that needs the same token."""
    if not re.fullmatch(r"\d{1,30}", media_id):
        raise WhatsAppError("bad media id")
    with httpx.Client(timeout=60, headers=_headers()) as http:
        meta = http.get(f"{_base()}/{media_id}")
        if meta.status_code >= 300:
            raise WhatsAppError(f"media lookup failed ({meta.status_code})")
        if int(meta.json().get("file_size") or 0) > limit:
            raise WhatsAppError("file too large")
        data = http.get(meta.json()["url"])
        if data.status_code >= 300:
            raise WhatsAppError(f"media download failed ({data.status_code})")
        if len(data.content) > limit:
            raise WhatsAppError("file too large")
        return data.content
