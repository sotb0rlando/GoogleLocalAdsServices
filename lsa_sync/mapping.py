"""Pure functions that turn Google data into GoHighLevel tags, notes and custom values."""

from __future__ import annotations

import datetime as dt

from .google_ads_lsa import Conversation, Lead, LsaSummary
from .google_business import GbpSummary


def _slug(value: str) -> str:
    return value.lower().replace("_", "-")


def lead_tags(lead: Lead, base_tags: list[str]) -> list[str]:
    tags = list(base_tags)
    tags.append(f"lsa-{_slug(lead.lead_type)}")
    tags.append(f"lsa-status-{_slug(lead.status)}")
    if lead.charged:
        tags.append("lsa-charged")
    if lead.credit_state == "CREDITED":
        tags.append("lsa-credited")
    elif lead.credit_state == "PENDING":
        tags.append("lsa-credit-pending")
    return list(dict.fromkeys(tags))


def conversation_line(c: Conversation) -> str:
    parts = [f"{c.event_time} {c.channel.replace('_', ' ').lower()} ({c.participant.lower()})"]
    if c.call_duration_seconds is not None:
        parts.append(f"{c.call_duration_seconds}s")
    if c.call_recording_url:
        parts.append(f"recording: {c.call_recording_url}")
    if c.message_text:
        parts.append(f'"{c.message_text}"')
    return " - ".join(parts)


def lead_note(lead: Lead) -> str:
    lines = [
        f"Google Local Services lead {lead.id}",
        f"Type: {lead.lead_type.replace('_', ' ').title()}",
        f"Status: {lead.status.replace('_', ' ').title()}",
        f"Received: {lead.created}",
        f"Charged: {'yes' if lead.charged else 'no'}",
    ]
    if lead.credit_state:
        lines.append(f"Credit: {lead.credit_state.title()}")
    if lead.note:
        lines.append(f"LSA note: {lead.note}")
    if lead.conversations:
        lines.append("")
        lines.append("Conversation:")
        lines.extend(f"- {conversation_line(c)}" for c in lead.conversations)
    return "\n".join(lines)


def new_conversations_note(lead: Lead, conversations: list[Conversation]) -> str:
    lines = [f"New activity on Google Local Services lead {lead.id}:"]
    lines.extend(f"- {conversation_line(c)}" for c in conversations)
    return "\n".join(lines)


def _money(value: float | None) -> str:
    return "" if value is None else f"{value:.2f}"


def custom_values(prefix: str, lsa: LsaSummary | None, gbp: GbpSummary | None,
                  now: dt.datetime | None = None) -> dict[str, str]:
    """Return {custom value name: value}. Names are stable so GHL dashboards and
    templates can reference them as {{custom_values.<key>}}."""
    values: dict[str, str] = {}
    if lsa:
        d = lsa.window_days
        values.update({
            f"LSA Spend {d}d": _money(lsa.cost),
            f"LSA Leads {d}d": str(lsa.leads),
            f"LSA Charged Leads {d}d": str(lsa.charged_leads),
            f"LSA Credited Leads {d}d": str(lsa.credited_leads),
            f"LSA Cost Per Lead {d}d": _money(lsa.cost_per_charged_lead),
            f"LSA Impressions {d}d": str(lsa.impressions),
        })
    if gbp:
        d = gbp.window_days
        values.update({
            "GBP Rating": "" if gbp.average_rating is None else f"{gbp.average_rating:.1f}",
            "GBP Review Count": str(gbp.total_reviews),
            f"GBP New Reviews {d}d": str(gbp.new_reviews),
            f"GBP Unanswered Reviews {d}d": str(gbp.unanswered_new_reviews),
            f"GBP Calls {d}d": str(gbp.calls),
            f"GBP Website Clicks {d}d": str(gbp.website_clicks),
            f"GBP Direction Requests {d}d": str(gbp.direction_requests),
            f"GBP Impressions {d}d": str(gbp.impressions),
        })
    if values:
        stamp = (now or dt.datetime.now(dt.timezone.utc)).strftime("%Y-%m-%d %H:%M UTC")
        values["LSA GBP Last Sync"] = stamp
    return {f"{prefix}{k}": v for k, v in values.items()}
