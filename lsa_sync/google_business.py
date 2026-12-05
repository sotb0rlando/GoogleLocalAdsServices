"""Read Google Business Profile reviews and performance metrics.

Reviews: My Business API v4, accounts.locations.reviews.list
Metrics: Business Profile Performance API v1, locations.fetchMultiDailyMetricsTimeSeries
Both need the https://www.googleapis.com/auth/business.manage scope and an
approved Business Profile API project (new projects start with a quota of 0).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from .config import ClientConfig, Settings

REVIEWS_URL = "https://mybusiness.googleapis.com/v4/accounts/{account}/locations/{location}/reviews"
PERFORMANCE_URL = (
    "https://businessprofileperformance.googleapis.com/v1/locations/{location}"
    ":fetchMultiDailyMetricsTimeSeries"
)
DAILY_METRICS = [
    "CALL_CLICKS",
    "WEBSITE_CLICKS",
    "BUSINESS_DIRECTION_REQUESTS",
    "BUSINESS_IMPRESSIONS_DESKTOP_MAPS",
    "BUSINESS_IMPRESSIONS_DESKTOP_SEARCH",
    "BUSINESS_IMPRESSIONS_MOBILE_MAPS",
    "BUSINESS_IMPRESSIONS_MOBILE_SEARCH",
]
STAR_VALUES = {"ONE": 1, "TWO": 2, "THREE": 3, "FOUR": 4, "FIVE": 5}


@dataclass
class GbpSummary:
    window_days: int
    average_rating: float | None
    total_reviews: int
    new_reviews: int
    unanswered_new_reviews: int
    calls: int
    website_clicks: int
    direction_requests: int
    impressions: int


def build_session(settings: Settings):
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2.credentials import Credentials

    creds = Credentials(
        token=None,
        refresh_token=settings.google_refresh_token,
        client_id=settings.google_oauth_client_id,
        client_secret=settings.google_oauth_client_secret,
        token_uri="https://oauth2.googleapis.com/token",
    )
    return AuthorizedSession(creds)


def _parse_time(value: str) -> dt.datetime:
    # e.g. 2026-11-30T14:03:11.123456Z
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


class GbpReader:
    def __init__(self, session):
        self._session = session

    def _get(self, url: str, params):
        resp = self._session.get(url, params=params, timeout=60)
        if resp.status_code >= 400:
            raise RuntimeError(f"Business Profile API {resp.status_code}: {resp.text[:500]}")
        return resp.json()

    def reviews(self, client: ClientConfig, days: int) -> tuple[float | None, int, int, int]:
        """Return (average rating, total reviews, new reviews in window, unanswered new)."""
        url = REVIEWS_URL.format(account=client.gbp_account_number,
                                 location=client.gbp_location_number)
        cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
        params = {"pageSize": 50, "orderBy": "updateTime desc"}
        average = None
        total = new = unanswered = 0
        first = True
        while True:
            data = self._get(url, params)
            if first:
                average = data.get("averageRating")
                total = int(data.get("totalReviewCount", 0))
                first = False
            reached_old = False
            for review in data.get("reviews", []):
                created = review.get("createTime")
                if not created:
                    continue
                if _parse_time(created) >= cutoff:
                    new += 1
                    if not review.get("reviewReply"):
                        unanswered += 1
                elif _parse_time(review.get("updateTime", created)) < cutoff:
                    reached_old = True
            token = data.get("nextPageToken")
            if not token or reached_old:
                break
            params = {**params, "pageToken": token}
        return (round(float(average), 2) if average is not None else None), total, new, unanswered

    def metrics(self, client: ClientConfig, days: int) -> dict[str, int]:
        # Performance data lags by a few days; the window still ends yesterday.
        end = dt.date.today() - dt.timedelta(days=1)
        start = end - dt.timedelta(days=days - 1)
        params = [("dailyMetrics", m) for m in DAILY_METRICS] + [
            ("dailyRange.start_date.year", start.year),
            ("dailyRange.start_date.month", start.month),
            ("dailyRange.start_date.day", start.day),
            ("dailyRange.end_date.year", end.year),
            ("dailyRange.end_date.month", end.month),
            ("dailyRange.end_date.day", end.day),
        ]
        data = self._get(PERFORMANCE_URL.format(location=client.gbp_location_number), params)
        totals = {m: 0 for m in DAILY_METRICS}
        for multi in data.get("multiDailyMetricTimeSeries", []):
            for series in multi.get("dailyMetricTimeSeries", []):
                metric = series.get("dailyMetric")
                for point in series.get("timeSeries", {}).get("datedValues", []):
                    if metric in totals:
                        totals[metric] += int(point.get("value", 0) or 0)
        return totals

    def summary(self, client: ClientConfig, days: int) -> GbpSummary:
        average, total, new, unanswered = self.reviews(client, days)
        m = self.metrics(client, days)
        return GbpSummary(
            window_days=days,
            average_rating=average,
            total_reviews=total,
            new_reviews=new,
            unanswered_new_reviews=unanswered,
            calls=m["CALL_CLICKS"],
            website_clicks=m["WEBSITE_CLICKS"],
            direction_requests=m["BUSINESS_DIRECTION_REQUESTS"],
            impressions=sum(v for k, v in m.items() if k.startswith("BUSINESS_IMPRESSIONS")),
        )
