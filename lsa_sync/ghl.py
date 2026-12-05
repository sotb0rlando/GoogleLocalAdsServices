"""Minimal GoHighLevel (LeadConnector) API v2 client for one sub-account.

Auth is a Private Integration token created inside the sub-account
(Settings > Private Integrations). Required scopes:
  contacts.write, contacts.readonly, locations/customValues.write,
  locations/customValues.readonly, and opportunities.write if a pipeline is set.
"""

from __future__ import annotations

import time

import requests

BASE_URL = "https://services.leadconnectorhq.com"
API_VERSION = "2021-07-28"


class GhlError(RuntimeError):
    pass


class GhlClient:
    def __init__(self, token: str, location_id: str, session: requests.Session | None = None):
        self.location_id = location_id
        self._session = session or requests.Session()
        self._session.headers.update({
            "Authorization": f"Bearer {token}",
            "Version": API_VERSION,
            "Accept": "application/json",
        })
        self._custom_values: dict[str, dict] | None = None

    def _request(self, method: str, path: str, **kwargs) -> dict:
        for attempt in range(5):
            resp = self._session.request(method, BASE_URL + path, timeout=60, **kwargs)
            if resp.status_code == 429 or resp.status_code >= 500:
                time.sleep(min(2 ** attempt, 30))
                continue
            if resp.status_code >= 400:
                raise GhlError(f"{method} {path} -> {resp.status_code}: {resp.text[:500]}")
            return resp.json() if resp.content else {}
        raise GhlError(f"{method} {path} kept failing after retries ({resp.status_code})")

    # Contacts -----------------------------------------------------------
    def upsert_contact(self, *, phone: str | None, name: str | None, source: str,
                       tags: list[str]) -> tuple[str, bool]:
        """Create or update a contact matched by phone. Returns (contact_id, is_new)."""
        body: dict = {"locationId": self.location_id, "source": source, "tags": tags}
        if phone:
            body["phone"] = phone
        if name:
            parts = name.strip().split(" ", 1)
            body["firstName"] = parts[0]
            if len(parts) > 1:
                body["lastName"] = parts[1]
        data = self._request("POST", "/contacts/upsert", json=body)
        contact = data.get("contact") or {}
        if not contact.get("id"):
            raise GhlError(f"Contact upsert returned no id: {data}")
        return contact["id"], bool(data.get("new"))

    def add_tags(self, contact_id: str, tags: list[str]) -> None:
        self._request("POST", f"/contacts/{contact_id}/tags", json={"tags": tags})

    def add_note(self, contact_id: str, body: str) -> None:
        self._request("POST", f"/contacts/{contact_id}/notes", json={"body": body})

    # Opportunities ------------------------------------------------------
    def upsert_opportunity(self, *, contact_id: str, pipeline_id: str, stage_id: str | None,
                           name: str, source: str) -> None:
        body = {
            "locationId": self.location_id,
            "pipelineId": pipeline_id,
            "contactId": contact_id,
            "name": name,
            "status": "open",
            "source": source,
        }
        if stage_id:
            body["pipelineStageId"] = stage_id
        self._request("POST", "/opportunities/upsert", json=body)

    # Custom values ------------------------------------------------------
    def _load_custom_values(self) -> dict[str, dict]:
        if self._custom_values is None:
            data = self._request("GET", f"/locations/{self.location_id}/customValues")
            self._custom_values = {cv["name"]: cv for cv in data.get("customValues", [])}
        return self._custom_values

    def set_custom_value(self, name: str, value: str) -> None:
        existing = self._load_custom_values().get(name)
        if existing:
            if str(existing.get("value", "")) == value:
                return
            self._request("PUT", f"/locations/{self.location_id}/customValues/{existing['id']}",
                          json={"name": name, "value": value})
            existing["value"] = value
        else:
            data = self._request("POST", f"/locations/{self.location_id}/customValues",
                                 json={"name": name, "value": value})
            created = data.get("customValue") or {"name": name, "value": value, "id": None}
            self._custom_values[name] = created

    def check_access(self) -> int:
        return len(self._load_custom_values())
