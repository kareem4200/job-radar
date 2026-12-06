"""Confirmed Telegram outcomes; uncertain sends are retried by the outbox.

Telegram has no sendMessage idempotency key. A lost response after server
acceptance may therefore cause a duplicate when the outbox retries.
"""
from dataclasses import dataclass
import html

import requests

from job_radar.config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from job_radar.models import RawJob


@dataclass(frozen=True)
class DeliveryResult:
    delivered: bool
    error: str | None = None
    retry_after: float = 0
    message_id: int | None = None


def send_telegram_message(text: str) -> DeliveryResult:
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return DeliveryResult(False, "Telegram credentials are not configured", 3600)
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
            data={"chat_id": TELEGRAM_CHAT_ID, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True},
            timeout=15,
        )
        data = response.json()
    except requests.RequestException:
        # requests exceptions can contain the bot token; never print them.
        return DeliveryResult(False, "Telegram transport failed; delivery unconfirmed")
    except ValueError:
        return DeliveryResult(False, "Telegram returned an invalid response; delivery unconfirmed")
    if not response.ok or not isinstance(data, dict) or data.get("ok") is not True:
        parameters = (data.get("parameters") or {}) if isinstance(data, dict) else {}
        try:
            retry = max(0, float(parameters.get("retry_after", 0)))
        except (TypeError, ValueError):
            retry = 0
        return DeliveryResult(False, f"Telegram rejected message (HTTP {response.status_code})", retry)
    result = data.get("result") or {}
    return DeliveryResult(True, message_id=result.get("message_id"))


def format_error_alert(errors: list[str]) -> str:
    text = f"⚠️ <b>job-radar: {len(errors)} error(s)</b>"
    for error in errors:
        line = "\n" + html.escape(error[:500])
        if len(text) + len(line) > 3500:
            return text + "\n… (truncated)"
        text += line
    return text


def format_job_alert(job: RawJob, score: int, matched: list[str], track: str | None = None) -> str:
    def safe(value, limit):
        value = str(value or "")
        return html.escape(value[:limit] + ("…" if len(value) > limit else ""), quote=True)

    standing_call = "standing call" in (getattr(job, "employment_type", None) or "").casefold()
    heading = "Research opportunity" if standing_call else "New job"
    lines = [
        f"🚨 <b>{heading} — {safe(job.company, 100)}</b>",
        f"<b>{safe(job.title, 220)}</b>",
        f"📍 {safe(job.location or 'Germany (verified source)', 200)}",
    ]
    employer = getattr(job, "employer", None)
    if employer and employer != job.company:
        lines.append(f"Employer/institute: {safe(employer, 180)}")
    if track:
        lines.append(f"Track: {safe(track, 60)}")
    for label, field in (("Deadline", "deadline"), ("Funding", "funding"), ("Employment", "employment_type")):
        if getattr(job, field, None):
            lines.append(f"{label}: {safe(getattr(job, field), 200)}")
    lines.extend([
        f"Score: {score} | Matched: {safe(', '.join(matched) or '-', 400)}",
        f"Source: {safe(job.source, 60)}",
        safe(job.url, 1600),
    ])
    return "\n".join(lines)
