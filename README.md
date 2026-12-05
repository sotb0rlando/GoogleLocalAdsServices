# LSA + Business Profile → GoHighLevel sync

Pulls Google **Local Services Ads** (LSA) leads, call/message activity and spend, plus
**Google Business Profile** reviews and performance, and pushes them into each client's
**GoHighLevel** sub-account. The GoHighLevel dashboards then do the reporting, so no
separate LSA dashboard subscription is needed.

One codebase serves any number of clients. An agency environment lists all of its
clients; a single company can run its own copy with only its own entry and credentials.

## What lands in GoHighLevel

| Google data | GoHighLevel |
|---|---|
| Each new LSA lead (call, message, booking) | Contact upserted by phone, source `Google LSA`, tags such as `lsa-lead`, `lsa-phone-call`, `lsa-charged`, `lsa-credited` |
| Lead details and conversation (call length, recording link, message text) | Note on the contact; later activity is added as a new note |
| Lead status or credit changes | Updated tags on the contact |
| New lead (optional) | Opportunity in the pipeline/stage you choose |
| LSA spend, leads, charged/credited leads, cost per lead, impressions (last 30 days) | Custom values, e.g. `LSA Spend 30d`, `LSA Cost Per Lead 30d` |
| GBP rating, review count, new and unanswered reviews, calls, website clicks, direction requests, impressions | Custom values, e.g. `GBP Rating`, `GBP Calls 30d` |
| Time of the last successful sync | Custom value `LSA GBP Last Sync` |

Use the contacts, tags and opportunities in GHL dashboard widgets (leads by source, by tag,
pipeline value). Custom values can be shown anywhere GHL accepts `{{custom_values.…}}`.

## How it works

```
lsa_sync/
  config.py          env vars + clients.yaml
  google_ads_lsa.py  LSA leads, conversations, spend (Google Ads API, GAQL)
  google_business.py GBP reviews (My Business v4) + performance (Performance API v1)
  ghl.py             GoHighLevel API v2 client (contacts, notes, opportunities, custom values)
  mapping.py         Google data -> GHL tags, notes, custom values
  state.py           SQLite record of leads already pushed (prevents duplicate notes)
  sync.py            runs each client; one client's failure doesn't stop the others
```

LSA data comes from the Google Ads API because Google retired the Local Services API's
detailed lead report. The pinned `google-ads` library (35.1.0) talks to API **v26**.

## Setup

Full checklist, including the Google approvals that take time: [docs/SETUP.md](docs/SETUP.md).

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env               # fill in Google credentials and GHL tokens
cp clients.example.yaml clients.yaml   # list your clients
python -m lsa_sync authorize       # one time: sign in with Google, copy the refresh token into .env
python -m lsa_sync check           # confirms access to every client's Google Ads, GBP and GHL
python -m lsa_sync sync --dry-run  # reads Google, logs what it would write to GHL
python -m lsa_sync sync            # does it for real
```

Run one client with `--client <key>` (repeatable).

## Running it on a schedule

`.github/workflows/sync.yml` runs the sync every 30 minutes in GitHub Actions. It stays off
until you set the repository **variable** `SYNC_ENABLED` to `true`. Before that, add these
repository **secrets**: `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`,
`GOOGLE_REFRESH_TOKEN`, `GOOGLE_ADS_DEVELOPER_TOKEN`, optional `GOOGLE_ADS_LOGIN_CUSTOMER_ID`,
`CLIENTS_YAML` (the whole contents of your `clients.yaml`), and one `GHL_TOKEN_<KEY>` per client.
Use a **private** repository for any environment holding real credentials.

You can also run `python -m lsa_sync sync` from cron on any server; keep `state/` between runs.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

## Security

- No credentials live in the code. Everything secret is an environment variable or a
  GitHub secret; `.env`, `clients.yaml` and `state/` are git-ignored.
- The Google refresh token can read every connected account. Store it like a password and
  revoke it at https://myaccount.google.com/permissions if it leaks.

## License

MIT, see [LICENSE](LICENSE).
