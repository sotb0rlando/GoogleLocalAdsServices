"""Command line entry point.

    python -m lsa_sync authorize          # one time: get GOOGLE_REFRESH_TOKEN
    python -m lsa_sync check              # verify every client's access
    python -m lsa_sync sync [--dry-run] [--client KEY ...]
"""

from __future__ import annotations

import argparse
import logging
import os
import sys

from dotenv import load_dotenv

from .config import ConfigError, load_settings

SCOPES = [
    "https://www.googleapis.com/auth/adwords",
    "https://www.googleapis.com/auth/business.manage",
]


def cmd_authorize(_args) -> int:
    from google_auth_oauthlib.flow import InstalledAppFlow

    client_id = os.environ.get("GOOGLE_OAUTH_CLIENT_ID")
    client_secret = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET")
    if not client_id or not client_secret:
        print("Set GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET first.", file=sys.stderr)
        return 2
    flow = InstalledAppFlow.from_client_config(
        {"installed": {
            "client_id": client_id,
            "client_secret": client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": ["http://localhost"],
        }},
        scopes=SCOPES,
    )
    creds = flow.run_local_server(port=0, prompt="consent", access_type="offline")
    print("\nSign-in worked. Put this in your .env (or GitHub secret) as GOOGLE_REFRESH_TOKEN:\n")
    print(creds.refresh_token)
    print("\nTreat it like a password: anyone with it can read these Google accounts.")
    return 0


def cmd_check(args) -> int:
    settings = load_settings()
    clients = [c for c in settings.clients if not args.client or c.key in args.client]
    ok = True
    lsa = gbp = None
    if any(c.has_lsa for c in clients):
        from .google_ads_lsa import LsaReader, build_client
        lsa = LsaReader(build_client(settings))
    if any(c.has_gbp for c in clients):
        from .google_business import GbpReader, build_session
        gbp = GbpReader(build_session(settings))
    from .ghl import GhlClient

    for c in clients:
        print(f"{c.name} ({c.key})")
        checks = []
        if c.has_lsa:
            checks.append(("Google Ads / LSA", lambda c=c: f"account '{lsa.check_access(c)}'"))
        if c.has_gbp:
            checks.append(("Business Profile", lambda c=c: f"{gbp.reviews(c, 1)[1]} reviews"))
        checks.append(("GoHighLevel", lambda c=c: f"{GhlClient(c.ghl_token, c.ghl_location_id).check_access()} custom values"))
        for label, fn in checks:
            try:
                print(f"  OK    {label}: {fn()}")
            except Exception as exc:
                ok = False
                print(f"  FAIL  {label}: {exc}")
    return 0 if ok else 1


def cmd_sync(args) -> int:
    from .sync import run

    settings = load_settings()
    results = run(settings, only=args.client or None, dry_run=args.dry_run)
    failed = False
    for r in results:
        print(f"{r.key}: {r.new_leads} new leads, {r.updated_leads} updated, "
              f"{r.skipped_leads} skipped, {r.custom_values} custom values"
              + (f", {len(r.errors)} errors" if r.errors else ""))
        for e in r.errors:
            print(f"  error: {e}")
        failed = failed or bool(r.errors)
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="lsa_sync", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("authorize", help="Sign in with Google once and print a refresh token")
    for name, helptext in (("check", "Verify access for each client"),
                           ("sync", "Pull Google data and push it into GoHighLevel")):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("--client", action="append", metavar="KEY",
                       help="Only this client (repeatable)")
        if name == "sync":
            p.add_argument("--dry-run", action="store_true",
                           help="Read from Google but only log what would be written to GoHighLevel")
    args = parser.parse_args(argv)
    try:
        return {"authorize": cmd_authorize, "check": cmd_check, "sync": cmd_sync}[args.command](args)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
