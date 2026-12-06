"""Mission: scan cheapest fares over a ±N-day date grid and alert on deals."""
from __future__ import annotations

import logging
import random
import time
from datetime import date, timedelta

from . import notify
from .providers import google, serpapi
from .store import Store

log = logging.getLogger(__name__)
PROVIDERS = {"google": google.search, "serpapi": serpapi.search}


def date_grid(m: dict, today: date) -> list[tuple[str, str | None]]:
    flex = int(m["flex_days"])
    dep0 = date.fromisoformat(str(m["depart_date"]))
    ret0 = date.fromisoformat(str(m["return_date"])) if m.get("return_date") else None
    deps = [dep0 + timedelta(days=d) for d in range(-flex, flex + 1)]
    deps = [d for d in deps if d > today]
    if ret0 is None:
        return [(d.isoformat(), None) for d in deps]
    rets = [ret0 + timedelta(days=d) for d in range(-flex, flex + 1)]
    # Centre dates first so the most likely trip is checked on the first run.
    combos = sorted(
        ((d, r) for d in deps for r in rets if r > d),
        key=lambda p: abs((p[0] - dep0).days) + abs((p[1] - ret0).days),
    )
    return [(d.isoformat(), r.isoformat()) for d, r in combos]


def run(m: dict, store: Store) -> None:
    mid = m["id"]
    grid = date_grid(m, date.today())
    if not grid:
        log.info("[%s] all dates are in the past, skipping", mid)
        return

    n = min(int(m["max_queries_per_run"]), len(grid))
    cursor = int(store.get(mid, "cursor", 0)) % len(grid)
    batch = [grid[(cursor + i) % len(grid)] for i in range(n)]
    store.set(mid, "cursor", (cursor + n) % len(grid))

    search = PROVIDERS[m["provider"]]
    best = None
    errors = 0
    for i, (dep, ret) in enumerate(batch):
        try:
            fares = search(m, dep, ret)
        except Exception as e:  # noqa: BLE001
            errors += 1
            log.warning("[%s] %s/%s failed: %s", mid, dep, ret, e)
            fares = []
        store.add_fares(mid, fares)
        if fares:
            cheapest = min(fares, key=lambda f: f.price)
            log.info("[%s] %s → %s: %d options, cheapest %.0f %s (%s)",
                     mid, dep, ret or "one-way", len(fares), cheapest.price, cheapest.currency, cheapest.airlines)
            if best is None or cheapest.price < best.price:
                best = cheapest
        if m["provider"] == "google" and i < len(batch) - 1:
            time.sleep(random.uniform(4, 10))  # be polite, avoid getting blocked

    log.info("[%s] run done: %d combos (grid %d), %d errors, best=%s",
             mid, len(batch), len(grid), errors, f"{best.price:.0f}" if best else "none")

    # Health: warn if several runs in a row return nothing (likely blocked or layout change).
    empties = 0 if best else int(store.get(mid, "empty_runs", 0)) + 1
    store.set(mid, "empty_runs", empties)
    if empties == 3:
        notify.send(f"⚠️ Flight agent: {m['name']}", "3 runs in a row returned no fares. "
                    "The provider may be blocking requests; check logs or switch provider to serpapi.")

    if best is None or m.get("alert_below") is None or best.price >= float(m["alert_below"]):
        return
    last_price = float(store.get(mid, "last_alert_price", "inf"))
    last_ts = float(store.get(mid, "last_alert_ts", 0))
    cooled = time.time() - last_ts > float(m["alert_cooldown_hours"]) * 3600
    if best.price < last_price or cooled:
        store.set(mid, "last_alert_price", best.price)
        store.set(mid, "last_alert_ts", time.time())
        notify.send(f"✈️ Deal: {m['name']} {best.price:.0f} {best.currency}", format_fare(m, best))


def format_fare(m: dict, f) -> str:
    h, mn = divmod(f.duration_min, 60)
    dates = f"{f.depart_date} → {f.return_date}" if f.return_date else f"{f.depart_date} (one-way)"
    return (
        f"{m['origin']} → {m['destination']}  {dates}\n"
        f"Price: {f.price:.0f} {f.currency} (threshold {m['alert_below']}, incl. {m['checked_bags']} checked bag)\n"
        f"Airlines: {f.airlines} | stops: {f.stops} | outbound flight time {h}h{mn:02d}\n"
        f"Route: {f.summary}\n{f.link}"
    )
