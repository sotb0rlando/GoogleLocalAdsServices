import datetime as dt

from lsa_sync import mapping
from lsa_sync.google_ads_lsa import Conversation, Lead, LsaSummary
from lsa_sync.google_business import GbpSummary


def make_lead(**kw):
    base = dict(id="42", lead_type="PHONE_CALL", status="ACTIVE", created="2026-12-01 10:00:00",
                consumer_name="Pat Doe", phone="+15555550100", category_id=None, service_id=None,
                charged=True, credit_state=None, note=None)
    base.update(kw)
    return Lead(**base)


def test_lead_tags():
    tags = mapping.lead_tags(make_lead(credit_state="CREDITED"), ["lsa-lead"])
    assert tags == ["lsa-lead", "lsa-phone-call", "lsa-status-active", "lsa-charged", "lsa-credited"]


def test_lead_note_includes_conversation():
    lead = make_lead(conversations=[Conversation(
        id="1", channel="PHONE_CALL", participant="CONSUMER", event_time="2026-12-01 10:00:05",
        call_duration_seconds=95, call_recording_url="https://example.com/r")])
    note = mapping.lead_note(lead)
    assert "lead 42" in note and "95s" in note and "https://example.com/r" in note


def test_custom_values():
    lsa = LsaSummary(window_days=30, cost=300.0, impressions=1000, clicks=50, leads=12,
                     charged_leads=10, credited_leads=1)
    gbp = GbpSummary(window_days=30, average_rating=4.83, total_reviews=210, new_reviews=5,
                     unanswered_new_reviews=2, calls=40, website_clicks=60,
                     direction_requests=15, impressions=5000)
    values = mapping.custom_values("", lsa, gbp, now=dt.datetime(2026, 12, 5, 4, 0))
    assert values["LSA Spend 30d"] == "300.00"
    assert values["LSA Cost Per Lead 30d"] == "30.00"
    assert values["GBP Rating"] == "4.8"
    assert values["LSA GBP Last Sync"] == "2026-12-05 04:00 UTC"
    assert mapping.custom_values("", None, None) == {}


def test_cost_per_lead_with_no_charged_leads():
    lsa = LsaSummary(30, 0.0, 0, 0, 0, 0, 0)
    assert mapping.custom_values("X ", lsa, None)["X LSA Cost Per Lead 30d"] == ""
