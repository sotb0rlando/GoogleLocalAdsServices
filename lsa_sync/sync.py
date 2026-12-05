"""Orchestrates one sync run: Google -> GoHighLevel, client by client."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from . import mapping
from .config import ClientConfig, Settings
from .ghl import GhlClient
from .google_ads_lsa import Lead
from .state import StateStore

log = logging.getLogger(__name__)


@dataclass
class ClientResult:
    key: str
    new_leads: int = 0
    updated_leads: int = 0
    skipped_leads: int = 0
    custom_values: int = 0
    errors: list[str] = field(default_factory=list)


class DryRunGhl:
    """Stands in for GhlClient and logs what would be written."""

    def __init__(self, location_id: str):
        self.location_id = location_id
        self._n = 0

    def upsert_contact(self, *, phone, name, source, tags):
        self._n += 1
        log.info("[dry-run] upsert contact phone=%s name=%s tags=%s", phone, name, tags)
        return f"dry-run-{self._n}", True

    def add_tags(self, contact_id, tags):
        log.info("[dry-run] tag %s with %s", contact_id, tags)

    def add_note(self, contact_id, body):
        log.info("[dry-run] note on %s:\n%s", contact_id, body)

    def upsert_opportunity(self, **kwargs):
        log.info("[dry-run] upsert opportunity %s", kwargs)

    def set_custom_value(self, name, value):
        log.info("[dry-run] custom value %r = %r", name, value)


def sync_lead(client: ClientConfig, lead: Lead, ghl, state: StateStore,
              result: ClientResult) -> None:
    tags = mapping.lead_tags(lead, client.lead_tags)
    previous = state.get(client.key, lead.id)
    conv_ids = {c.id for c in lead.conversations}

    if previous is None:
        if not lead.phone:
            # GHL needs a phone or email to create a contact; LSA hides the
            # number on some leads (e.g. wiped out or health categories).
            log.warning("%s: lead %s has no phone number, skipped", client.key, lead.id)
            result.skipped_leads += 1
            return
        contact_id, _ = ghl.upsert_contact(phone=lead.phone, name=lead.consumer_name,
                                           source=client.lead_source, tags=tags)
        ghl.add_note(contact_id, mapping.lead_note(lead))
        if client.ghl_pipeline_id:
            ghl.upsert_opportunity(
                contact_id=contact_id,
                pipeline_id=client.ghl_pipeline_id,
                stage_id=client.ghl_pipeline_stage_id,
                name=f"LSA {lead.lead_type.replace('_', ' ').title()} - "
                     f"{lead.consumer_name or lead.phone}",
                source=client.lead_source,
            )
        state.save(client.key, lead.id, contact_id, lead.status, lead.credit_state, conv_ids)
        result.new_leads += 1
        return

    contact_id = previous["contact_id"]
    changed = False
    if (lead.status, lead.credit_state) != (previous["status"], previous["credit_state"]):
        ghl.add_tags(contact_id, tags)
        changed = True
    fresh = [c for c in lead.conversations if c.id not in previous["conversation_ids"]]
    if fresh:
        ghl.add_note(contact_id, mapping.new_conversations_note(lead, fresh))
        changed = True
    if changed:
        state.save(client.key, lead.id, contact_id, lead.status, lead.credit_state,
                   conv_ids | previous["conversation_ids"])
        result.updated_leads += 1


def sync_client(client: ClientConfig, settings: Settings, *, lsa_reader, gbp_reader,
                ghl, state: StateStore) -> ClientResult:
    result = ClientResult(key=client.key)
    days = settings.window_days
    lsa_summary = gbp_summary = None

    if client.has_lsa and lsa_reader is not None:
        try:
            leads = lsa_reader.leads(client, days)
            for lead in leads:
                try:
                    sync_lead(client, lead, ghl, state, result)
                except Exception as exc:  # keep going with the other leads
                    log.exception("%s: lead %s failed", client.key, lead.id)
                    result.errors.append(f"lead {lead.id}: {exc}")
            lsa_summary = lsa_reader.summary(client, days, leads)
        except Exception as exc:
            log.exception("%s: Local Services read failed", client.key)
            result.errors.append(f"LSA: {exc}")

    if client.has_gbp and gbp_reader is not None:
        try:
            gbp_summary = gbp_reader.summary(client, days)
        except Exception as exc:
            log.exception("%s: Business Profile read failed", client.key)
            result.errors.append(f"GBP: {exc}")

    for name, value in mapping.custom_values(client.custom_value_prefix,
                                             lsa_summary, gbp_summary).items():
        try:
            ghl.set_custom_value(name, value)
            result.custom_values += 1
        except Exception as exc:
            log.exception("%s: custom value %s failed", client.key, name)
            result.errors.append(f"custom value {name}: {exc}")
    return result


def run(settings: Settings, *, only: list[str] | None = None, dry_run: bool = False,
        lsa_reader=None, gbp_reader=None, ghl_factory=None) -> list[ClientResult]:
    clients = [c for c in settings.clients if not only or c.key in only]
    if only:
        missing = set(only) - {c.key for c in clients}
        if missing:
            raise ValueError(f"Unknown client keys: {sorted(missing)}")

    if lsa_reader is None and any(c.has_lsa for c in clients):
        from .google_ads_lsa import LsaReader, build_client
        lsa_reader = LsaReader(build_client(settings))
    if gbp_reader is None and any(c.has_gbp for c in clients):
        from .google_business import GbpReader, build_session
        gbp_reader = GbpReader(build_session(settings))

    if ghl_factory is None:
        def ghl_factory(c: ClientConfig):
            if dry_run:
                return DryRunGhl(c.ghl_location_id)
            return GhlClient(c.ghl_token, c.ghl_location_id)

    state = StateStore(settings.state_db if not dry_run else settings.state_db.with_suffix(".dry-run.db"))
    results = []
    try:
        for client in clients:
            log.info("Syncing %s (%s)", client.name, client.key)
            try:
                ghl = ghl_factory(client)
            except Exception as exc:
                results.append(ClientResult(key=client.key, errors=[str(exc)]))
                continue
            results.append(sync_client(client, settings, lsa_reader=lsa_reader,
                                       gbp_reader=gbp_reader, ghl=ghl, state=state))
    finally:
        state.close()
    return results
