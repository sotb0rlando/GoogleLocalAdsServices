# Setup checklist

Start the Google approvals first. They take days to weeks, and nothing works without them.

## 1. Google Cloud project

1. Create (or reuse) a Google Cloud project for this environment.
2. Enable these APIs:
   - **Google Ads API**
   - **My Business Account Management API**
   - **My Business Business Information API**
   - **Business Profile Performance API**
   - **Google My Business API** (v4, used for reviews)
3. OAuth consent screen: type **Internal** if every user is in your Google Workspace,
   otherwise **External** and publish it. The scopes used are
   `https://www.googleapis.com/auth/adwords` and
   `https://www.googleapis.com/auth/business.manage`.
4. Credentials → Create OAuth client ID → **Desktop app**. This gives
   `GOOGLE_OAUTH_CLIENT_ID` and `GOOGLE_OAUTH_CLIENT_SECRET`.

## 2. Approvals to request

| What | Where | Why |
|---|---|---|
| Google Ads API developer token, **Basic access** (or Standard) | Google Ads manager (MCC) account → Tools → API Center | A new token only has Test access and cannot read real accounts |
| Business Profile API access | Google's "GBP API contact form" (search "Business Profile APIs prerequisites") | New projects get a quota of 0 until Google approves them |

## 3. Google sign-in

Use one Google user that can see every client's Google Ads account (best through the
manager account) and manages each client's Business Profile. Then:

```bash
python -m lsa_sync authorize
```

A browser opens; sign in and approve. Copy the printed refresh token into
`GOOGLE_REFRESH_TOKEN`. If the clients are linked under a manager account, set
`GOOGLE_ADS_LOGIN_CUSTOMER_ID` to that manager's 10-digit ID.

## 4. GoHighLevel, per client sub-account

1. In the sub-account: **Settings → Private Integrations → Create new integration**.
2. Give it these scopes: View/Edit Contacts, View/Edit Custom Values, and Edit Opportunities
   if you want opportunities created.
3. Copy the token (it is shown once) into `GHL_TOKEN_<CLIENT_KEY>`.
4. Note the sub-account's Location ID (Settings → Business Profile) for `ghl_location_id`.
5. Optional: pick a pipeline and stage for LSA leads and note their IDs.

## 5. Finding the IDs for clients.yaml

- **google_ads_customer_id**: shown at the top of the client's Google Ads account (xxx-xxx-xxxx).
- **gbp_account_id / gbp_location_id**: list them with the Business Profile API explorer
  (Account Management `accounts.list`, then Business Information `accounts.locations.list`).
  They look like `accounts/123…` and `locations/456…`.

## 6. Verify and turn it on

```bash
python -m lsa_sync check
python -m lsa_sync sync --dry-run
python -m lsa_sync sync
```

For GitHub Actions, add the secrets listed in the README, then set the repository variable
`SYNC_ENABLED=true`.

## Notes and limits

- Google is moving Local Services Ads campaigns to a Performance Max campaign type with
  pay-per-lead goals. Leads should still appear in `local_services_lead`, but if spend
  drops to 0 after a client's migration, set `lsa_campaign_ids` for that client.
- LSA hides the consumer's phone number on some leads (wiped-out leads, health
  categories). Those leads are skipped and logged, because GHL needs a phone to match a contact.
- GoHighLevel already connects to Business Profile natively for reviews and messages.
  This tool adds the review and performance numbers as custom values for dashboards; it
  does not replace GHL's own review replies.
