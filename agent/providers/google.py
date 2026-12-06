"""Google Flights provider via the fast-flights scraper (no API key)."""
from __future__ import annotations

import logging

from fast_flights import FlightQuery, FlightsNotFound, Passengers, create_query, get_flights

from .base import Fare

log = logging.getLogger(__name__)


def _fmt(dt) -> str:
    y, m, d = dt.date
    hh, mm = dt.time
    return f"{y:04d}-{m:02d}-{d:02d} {hh:02d}:{mm:02d}"


def search(m: dict, depart: str, ret: str | None) -> list[Fare]:
    legs = [FlightQuery(date=depart, from_airport=m["origin"], to_airport=m["destination"])]
    if ret:
        legs.append(FlightQuery(date=ret, from_airport=m["destination"], to_airport=m["origin"]))

    q = create_query(
        flights=legs,
        trip="round-trip" if ret else "one-way",
        seat=m["seat"],
        passengers=Passengers(adults=m["adults"]),
        currency=m["currency"],
        language="en-US",
        max_stops=m.get("max_stops"),
        checked_bags=m["checked_bags"],
    )
    try:
        results = get_flights(q, proxy=m.get("proxy"))
    except FlightsNotFound:
        return []

    fares: list[Fare] = []
    for r in results:
        if not r.price:
            continue
        segs = r.flights
        fares.append(
            Fare(
                price=float(r.price),
                currency=m["currency"],
                depart_date=depart,
                return_date=ret,
                airlines=", ".join(r.airlines),
                stops=max(len(segs) - 1, 0),
                duration_min=sum(s.duration for s in segs),
                summary=" → ".join([segs[0].from_airport.code] + [s.to_airport.code for s in segs])
                + (f" (dep {_fmt(segs[0].departure)})" if segs else ""),
                link=q.url(),
            )
        )
    return fares
