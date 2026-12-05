import pytest

from lsa_sync.config import ConfigError, parse_clients


def test_parses_minimal_client_and_defaults_token_env():
    [c] = parse_clients("""
clients:
  - key: example-roofing
    name: Example Roofing
    ghl_location_id: loc123
    google_ads_customer_id: 123-456-7890
""")
    assert c.google_ads_customer_id == "1234567890"
    assert c.ghl_token_env == "GHL_TOKEN_EXAMPLE_ROOFING"
    assert c.has_lsa and not c.has_gbp
    assert c.lead_tags == ["lsa-lead"]


def test_gbp_requires_account():
    with pytest.raises(ConfigError, match="gbp_account_id"):
        parse_clients("""
clients:
  - {key: a, name: A, ghl_location_id: x, gbp_location_id: locations/1}
""")


@pytest.mark.parametrize("text, message", [
    ("clients: []", "empty"),
    ("clients:\n  - {key: a, name: A}", "ghl_location_id"),
    ("clients:\n  - {key: A B, name: A, ghl_location_id: x}", "lowercase"),
    ("clients:\n  - {key: a, name: A, ghl_location_id: x, typo: 1}", "unknown"),
    ("clients:\n  - {key: a, name: A, ghl_location_id: x, google_ads_customer_id: 12}", "10 digits"),
    ("clients:\n  - {key: a, name: A, ghl_location_id: x}\n  - {key: a, name: B, ghl_location_id: y}", "twice"),
])
def test_rejects_bad_config(text, message):
    with pytest.raises(ConfigError, match=message):
        parse_clients(text)


def test_missing_token_is_clear(monkeypatch):
    [c] = parse_clients("clients:\n  - {key: a, name: A, ghl_location_id: x}")
    monkeypatch.delenv("GHL_TOKEN_A", raising=False)
    with pytest.raises(ConfigError, match="GHL_TOKEN_A"):
        _ = c.ghl_token
