"""SerpApi Google Flights provider (paid, more stable than scraping).

Needs SERPAPI_KEY. Note quota: free plan = 250 searches/month, so lower
interval_minutes / max_queries_per_run accordingly.
"""
from __future__ import annotations

import os

import requests

from .base import Fare

SEAT_CLASS = {"economy": 1, "premium-economy": 2, "business": 3, "first": 4}


def search(m: dict, depart: str, ret: str | None) -> list[Fare]:
    key = os.environ.get("SERPAPI_KEY")
    if not key:
        raise RuntimeError("provider=serpapi but SERPAPI_KEY is not set")
    params = {
        "engine": "google_flights",
        "departure_id": m["origin"],
        "arrival_id": m["destination"],
        "outbound_date": depart,
        "type": 1 if ret else 2,
        "currency": m["currency"],
        "hl": "en",
        "adults": m["adults"],
        "travel_class": SEAT_CLASS[m["seat"]],
        "bags": m["checked_bags"],
        "api_key": key,
    }
    if ret:
        params["return_date"] = ret
    if m.get("max_stops") is not None:
        params["stops"] = m["max_stops"] + 1  # SerpApi: 1=nonstop, 2=≤1 stop, 3=≤2 stops
    r = requests.get("https://serpapi.com/search.json", params=params, timeout=60)
    r.raise_for_status()
    data = r.json()
    link = data.get("search_metadata", {}).get("google_flights_url", "")

    fares: list[Fare] = []
    for opt in data.get("best_flights", []) + data.get("other_flights", []):
        if "price" not in opt:
            continue
        segs = opt.get("flights", [])
        fares.append(
            Fare(
                price=float(opt["price"]),
                currency=m["currency"],
                depart_date=depart,
                return_date=ret,
                airlines=", ".join(dict.fromkeys(s.get("airline", "?") for s in segs)),
                stops=max(len(segs) - 1, 0),
                duration_min=int(opt.get("total_duration", 0)),
                summary=" → ".join(
                    [segs[0]["departure_airport"]["id"]] + [s["arrival_airport"]["id"] for s in segs]
                )
                if segs
                else "",
                link=link,
            )
        )
    return fares
