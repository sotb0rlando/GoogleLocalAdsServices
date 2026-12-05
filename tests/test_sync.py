from pathlib import Path

from lsa_sync.config import Settings, parse_clients
from lsa_sync.google_ads_lsa import Conversation, LsaSummary
from lsa_sync.sync import run
from tests.test_mapping import make_lead


class FakeGhl:
    def __init__(self):
        self.calls = []

    def upsert_contact(self, **kw):
        self.calls.append(("contact", kw))
        return "c1", True

    def add_tags(self, contact_id, tags):
        self.calls.append(("tags", contact_id, tags))

    def add_note(self, contact_id, body):
        self.calls.append(("note", contact_id, body))

    def upsert_opportunity(self, **kw):
        self.calls.append(("opportunity", kw))

    def set_custom_value(self, name, value):
        self.calls.append(("cv", name, value))


class FakeLsa:
    def __init__(self, leads):
        self.leads_list = leads

    def leads(self, client, days):
        return self.leads_list

    def summary(self, client, days, leads):
        return LsaSummary(days, 100.0, 10, 2, len(leads), len(leads), 0)


def settings(tmp_path: Path, extra=""):
    clients = parse_clients(f"""
clients:
  - key: demo
    name: Demo
    ghl_location_id: loc
    google_ads_customer_id: "1234567890"
{extra}""")
    return Settings("id", "secret", "refresh", "dev", None, 30, tmp_path / "s.db", clients)


def kinds(ghl):
    return [c[0] for c in ghl.calls]


def test_new_lead_then_no_duplicate(tmp_path):
    s = settings(tmp_path, "    ghl_pipeline_id: p1")
    lead = make_lead()
    ghl = FakeGhl()
    [r] = run(s, lsa_reader=FakeLsa([lead]), ghl_factory=lambda c: ghl)
    assert r.new_leads == 1 and not r.errors
    assert kinds(ghl)[:3] == ["contact", "note", "opportunity"]
    assert ("cv", "LSA Leads 30d", "1") in ghl.calls

    ghl2 = FakeGhl()
    [r2] = run(s, lsa_reader=FakeLsa([lead]), ghl_factory=lambda c: ghl2)
    assert r2.new_leads == 0 and r2.updated_leads == 0
    assert "contact" not in kinds(ghl2) and "note" not in kinds(ghl2)


def test_status_change_and_new_conversation_update_contact(tmp_path):
    s = settings(tmp_path)
    run(s, lsa_reader=FakeLsa([make_lead()]), ghl_factory=lambda c: FakeGhl())
    changed = make_lead(credit_state="CREDITED", conversations=[
        Conversation(id="9", channel="MESSAGE", participant="CONSUMER",
                     event_time="2026-12-02 09:00:00", message_text="still need help")])
    ghl = FakeGhl()
    [r] = run(s, lsa_reader=FakeLsa([changed]), ghl_factory=lambda c: ghl)
    assert r.updated_leads == 1
    assert ("tags", "c1") == ghl.calls[0][:2] and "lsa-credited" in ghl.calls[0][2]
    assert ghl.calls[1][0] == "note" and "still need help" in ghl.calls[1][2]


def test_lead_without_phone_is_skipped(tmp_path):
    ghl = FakeGhl()
    [r] = run(settings(tmp_path), lsa_reader=FakeLsa([make_lead(phone=None)]),
              ghl_factory=lambda c: ghl)
    assert r.skipped_leads == 1 and "contact" not in kinds(ghl)


def test_lsa_failure_is_reported_not_raised(tmp_path):
    class Broken(FakeLsa):
        def leads(self, client, days):
            raise RuntimeError("PERMISSION_DENIED")
    [r] = run(settings(tmp_path), lsa_reader=Broken([]), ghl_factory=lambda c: FakeGhl())
    assert r.errors and "PERMISSION_DENIED" in r.errors[0]
