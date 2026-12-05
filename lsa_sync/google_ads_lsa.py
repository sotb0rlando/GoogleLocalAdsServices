"""Read Local Services Ads data through the Google Ads API.

Since the Local Services API's detailed lead report was retired, LSA leads,
lead conversations and spend are read from the Google Ads API with GAQL.
See https://developers.google.com/google-ads/api/docs/campaigns/local-service-campaigns
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from .config import ClientConfig, Settings

# google-ads 35.x ships API versions v23 to v26. Bump both together when upgrading.
GOOGLE_ADS_API_VERSION = "v26"


@dataclass
class Conversation:
    id: str
    channel: str
    participant: str
    event_time: str
    call_duration_seconds: int | None = None
    call_recording_url: str | None = None
    message_text: str | None = None


@dataclass
class Lead:
    id: str
    lead_type: str
    status: str
    created: str
    consumer_name: str | None
    phone: str | None
    category_id: str | None
    service_id: str | None
    charged: bool
    credit_state: str | None
    note: str | None
    conversations: list[Conversation] = field(default_factory=list)


@dataclass
class LsaSummary:
    window_days: int
    cost: float
    impressions: int
    clicks: int
    leads: int
    charged_leads: int
    credited_leads: int

    @property
    def cost_per_charged_lead(self) -> float | None:
        return round(self.cost / self.charged_leads, 2) if self.charged_leads else None


def build_client(settings: Settings):
    """Create a GoogleAdsClient from env-based settings (imported lazily)."""
    from google.ads.googleads.client import GoogleAdsClient

    config = {
        "developer_token": settings.google_ads_developer_token,
        "client_id": settings.google_oauth_client_id,
        "client_secret": settings.google_oauth_client_secret,
        "refresh_token": settings.google_refresh_token,
        "use_proto_plus": True,
    }
    if settings.google_ads_login_customer_id:
        config["login_customer_id"] = settings.google_ads_login_customer_id
    return GoogleAdsClient.load_from_dict(config, version=GOOGLE_ADS_API_VERSION)


def _enum_name(value) -> str:
    return getattr(value, "name", str(value))


def _since(days: int) -> str:
    start = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
    return start.strftime("%Y-%m-%d %H:%M:%S")


class LsaReader:
    def __init__(self, ads_client):
        self._client = ads_client
        self._service = ads_client.get_service("GoogleAdsService")

    def _search(self, customer_id: str, query: str):
        for batch in self._service.search_stream(customer_id=customer_id, query=query):
            yield from batch.results

    def leads(self, client: ClientConfig, days: int) -> list[Lead]:
        cid = client.google_ads_customer_id
        query = f"""
            SELECT
              local_services_lead.id,
              local_services_lead.lead_type,
              local_services_lead.lead_status,
              local_services_lead.creation_date_time,
              local_services_lead.category_id,
              local_services_lead.service_id,
              local_services_lead.contact_details.consumer_name,
              local_services_lead.contact_details.phone_number,
              local_services_lead.lead_charged,
              local_services_lead.credit_details.credit_state,
              local_services_lead.note.description
            FROM local_services_lead
            WHERE local_services_lead.creation_date_time >= '{_since(days)}'
            ORDER BY local_services_lead.creation_date_time
        """
        leads: dict[str, Lead] = {}
        for row in self._search(cid, query):
            lsl = row.local_services_lead
            lead = Lead(
                id=str(lsl.id),
                lead_type=_enum_name(lsl.lead_type),
                status=_enum_name(lsl.lead_status),
                created=lsl.creation_date_time,
                consumer_name=lsl.contact_details.consumer_name or None,
                phone=lsl.contact_details.phone_number or None,
                category_id=lsl.category_id or None,
                service_id=lsl.service_id or None,
                charged=bool(lsl.lead_charged),
                credit_state=_enum_name(lsl.credit_details.credit_state)
                if lsl.credit_details.credit_state else None,
                note=lsl.note.description or None,
            )
            leads[lead.id] = lead

        if leads:
            conv_query = f"""
                SELECT
                  local_services_lead_conversation.id,
                  local_services_lead_conversation.lead,
                  local_services_lead_conversation.conversation_channel,
                  local_services_lead_conversation.participant_type,
                  local_services_lead_conversation.event_date_time,
                  local_services_lead_conversation.phone_call_details.call_duration_millis,
                  local_services_lead_conversation.phone_call_details.call_recording_url,
                  local_services_lead_conversation.message_details.text
                FROM local_services_lead_conversation
                WHERE local_services_lead_conversation.event_date_time >= '{_since(days)}'
                ORDER BY local_services_lead_conversation.event_date_time
            """
            for row in self._search(cid, conv_query):
                c = row.local_services_lead_conversation
                lead_id = c.lead.split("/")[-1]
                if lead_id not in leads:
                    continue
                millis = c.phone_call_details.call_duration_millis
                leads[lead_id].conversations.append(
                    Conversation(
                        id=str(c.id),
                        channel=_enum_name(c.conversation_channel),
                        participant=_enum_name(c.participant_type),
                        event_time=c.event_date_time,
                        call_duration_seconds=round(millis / 1000) if millis else None,
                        call_recording_url=c.phone_call_details.call_recording_url or None,
                        message_text=c.message_details.text or None,
                    )
                )
        return list(leads.values())

    def summary(self, client: ClientConfig, days: int, leads: list[Lead]) -> LsaSummary:
        if client.lsa_campaign_ids:
            ids = ", ".join(str(int(i)) for i in client.lsa_campaign_ids)
            campaign_filter = f"campaign.id IN ({ids})"
        else:
            campaign_filter = "campaign.advertising_channel_type = 'LOCAL_SERVICES'"
        end = dt.date.today()
        start = end - dt.timedelta(days=days - 1)
        query = f"""
            SELECT metrics.cost_micros, metrics.impressions, metrics.clicks
            FROM campaign
            WHERE {campaign_filter}
              AND segments.date BETWEEN '{start.isoformat()}' AND '{end.isoformat()}'
        """
        cost_micros = impressions = clicks = 0
        for row in self._search(client.google_ads_customer_id, query):
            cost_micros += row.metrics.cost_micros
            impressions += row.metrics.impressions
            clicks += row.metrics.clicks
        return LsaSummary(
            window_days=days,
            cost=round(cost_micros / 1_000_000, 2),
            impressions=impressions,
            clicks=clicks,
            leads=len(leads),
            charged_leads=sum(1 for lead in leads if lead.charged),
            credited_leads=sum(1 for lead in leads if lead.credit_state == "CREDITED"),
        )

    def check_access(self, client: ClientConfig) -> str:
        rows = list(self._search(
            client.google_ads_customer_id,
            "SELECT customer.descriptive_name FROM customer LIMIT 1",
        ))
        return rows[0].customer.descriptive_name if rows else "(no name)"
