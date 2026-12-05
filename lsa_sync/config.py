"""Settings and per-client configuration.

Secrets come only from environment variables (or a local, git-ignored .env file).
The client list comes from a YAML file (CLIENTS_FILE, default ./clients.yaml) or,
for CI where files are awkward, from the CLIENTS_YAML environment variable.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml


class ConfigError(Exception):
    """Raised when required configuration is missing or invalid."""


def _digits(value: str | int | None) -> str | None:
    if value in (None, ""):
        return None
    cleaned = re.sub(r"\D", "", str(value))
    if len(cleaned) != 10:
        raise ConfigError(f"Google Ads customer ID must have 10 digits, got {value!r}")
    return cleaned


@dataclass
class ClientConfig:
    key: str
    name: str
    ghl_location_id: str
    ghl_token_env: str
    google_ads_customer_id: str | None = None
    gbp_account_id: str | None = None
    gbp_location_id: str | None = None
    ghl_pipeline_id: str | None = None
    ghl_pipeline_stage_id: str | None = None
    lead_tags: list[str] = field(default_factory=lambda: ["lsa-lead"])
    lead_source: str = "Google LSA"
    lsa_campaign_ids: list[str] = field(default_factory=list)
    custom_value_prefix: str = ""

    @property
    def ghl_token(self) -> str:
        token = os.environ.get(self.ghl_token_env, "").strip()
        if not token:
            raise ConfigError(
                f"Client {self.key!r}: environment variable {self.ghl_token_env} "
                "(GoHighLevel private integration token) is not set"
            )
        return token

    @property
    def has_lsa(self) -> bool:
        return bool(self.google_ads_customer_id)

    @property
    def has_gbp(self) -> bool:
        return bool(self.gbp_location_id)

    @property
    def gbp_location_number(self) -> str | None:
        if not self.gbp_location_id:
            return None
        return self.gbp_location_id.split("/")[-1]

    @property
    def gbp_account_number(self) -> str | None:
        if not self.gbp_account_id:
            return None
        return self.gbp_account_id.split("/")[-1]


@dataclass
class Settings:
    google_oauth_client_id: str
    google_oauth_client_secret: str
    google_refresh_token: str
    google_ads_developer_token: str | None
    google_ads_login_customer_id: str | None
    window_days: int
    state_db: Path
    clients: list[ClientConfig]

    def client(self, key: str) -> ClientConfig:
        for c in self.clients:
            if c.key == key:
                return c
        raise ConfigError(f"No client with key {key!r} in the client list")


def _env(name: str, required: bool = True) -> str | None:
    value = os.environ.get(name, "").strip()
    if required and not value:
        raise ConfigError(f"Environment variable {name} is not set (see .env.example)")
    return value or None


def parse_clients(text: str) -> list[ClientConfig]:
    data = yaml.safe_load(text) or {}
    raw_clients = data.get("clients") if isinstance(data, dict) else None
    if not raw_clients:
        raise ConfigError("Client list is empty: add at least one entry under 'clients:'")

    allowed = set(ClientConfig.__dataclass_fields__)
    clients: list[ClientConfig] = []
    seen: set[str] = set()
    for i, raw in enumerate(raw_clients):
        if not isinstance(raw, dict):
            raise ConfigError(f"Client #{i + 1} must be a mapping")
        unknown = set(raw) - allowed
        if unknown:
            raise ConfigError(f"Client #{i + 1}: unknown keys {sorted(unknown)}")
        for required in ("key", "name", "ghl_location_id"):
            if not raw.get(required):
                raise ConfigError(f"Client #{i + 1}: '{required}' is required")
        key = str(raw["key"])
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", key):
            raise ConfigError(f"Client key {key!r} must be lowercase letters, digits, - or _")
        if key in seen:
            raise ConfigError(f"Client key {key!r} is used twice")
        seen.add(key)

        values = dict(raw)
        values["key"] = key
        values.setdefault("ghl_token_env", "GHL_TOKEN_" + re.sub(r"\W", "_", key).upper())
        values["google_ads_customer_id"] = _digits(raw.get("google_ads_customer_id"))
        values["lsa_campaign_ids"] = [str(x) for x in raw.get("lsa_campaign_ids", [])]
        if raw.get("gbp_location_id") and not raw.get("gbp_account_id"):
            raise ConfigError(
                f"Client {key!r}: gbp_account_id is required when gbp_location_id is set "
                "(reviews are read through accounts/{account}/locations/{location})"
            )
        for k in ("ghl_location_id", "gbp_account_id", "gbp_location_id",
                  "ghl_pipeline_id", "ghl_pipeline_stage_id"):
            if values.get(k) is not None:
                values[k] = str(values[k])
        clients.append(ClientConfig(**values))
    return clients


def load_clients() -> list[ClientConfig]:
    inline = os.environ.get("CLIENTS_YAML", "").strip()
    if inline:
        return parse_clients(inline)
    path = Path(os.environ.get("CLIENTS_FILE", "clients.yaml"))
    if not path.exists():
        raise ConfigError(
            f"Client list not found at {path}. Copy clients.example.yaml to clients.yaml, "
            "or set CLIENTS_YAML."
        )
    return parse_clients(path.read_text())


def load_settings() -> Settings:
    try:
        window_days = int(os.environ.get("SYNC_WINDOW_DAYS", "30"))
    except ValueError as exc:
        raise ConfigError("SYNC_WINDOW_DAYS must be a whole number") from exc
    if not 1 <= window_days <= 90:
        raise ConfigError("SYNC_WINDOW_DAYS must be between 1 and 90")

    clients = load_clients()
    needs_ads = any(c.has_lsa for c in clients)
    return Settings(
        google_oauth_client_id=_env("GOOGLE_OAUTH_CLIENT_ID"),
        google_oauth_client_secret=_env("GOOGLE_OAUTH_CLIENT_SECRET"),
        google_refresh_token=_env("GOOGLE_REFRESH_TOKEN"),
        google_ads_developer_token=_env("GOOGLE_ADS_DEVELOPER_TOKEN", required=needs_ads),
        google_ads_login_customer_id=_digits(_env("GOOGLE_ADS_LOGIN_CUSTOMER_ID", required=False)),
        window_days=window_days,
        state_db=Path(os.environ.get("STATE_DB", "state/sync.db")),
        clients=clients,
    )
