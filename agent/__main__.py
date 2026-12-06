"""Flight Agent — runs missions from config/missions.yaml on their own schedules.

Usage:
  python -m agent                 # run forever (container default)
  python -m agent --once          # run every mission once and exit
  python -m agent --once yul-alg  # run one mission once
"""
from __future__ import annotations

import logging
import os
import sys
import time
from datetime import datetime

import yaml

from . import flight_scan, notify
from .store import Store

log = logging.getLogger("agent")
CONFIG = os.environ.get("MISSIONS_FILE", "config/missions.yaml")
DB = os.environ.get("DB_PATH", "data/agent.db")
DIGEST_HOUR = os.environ.get("DIGEST_HOUR", "8")  # local hour for the daily summary, "" to disable


def load_missions() -> list[dict]:
    with open(CONFIG) as fh:
        cfg = yaml.safe_load(fh)
    defaults = cfg.get("defaults", {})
    missions = [{**defaults, **m} for m in cfg.get("missions", [])]
    for m in missions:
        for k in ("id", "name", "origin", "destination", "depart_date"):
            if not m.get(k):
                raise ValueError(f"mission {m.get('id', '?')}: missing '{k}'")
        if m["provider"] not in flight_scan.PROVIDERS:
            raise ValueError(f"mission {m['id']}: unknown provider {m['provider']}")
    return missions


def digest(missions: list[dict], store: Store) -> None:
    lines = []
    for m in missions:
        price, n = store.best_since(m["id"], int(time.time()) - 86400)
        lines.append(f"• {m['name']}: " + (f"best {price:.0f} {m['currency']} ({n} fares seen)" if price else "no fares"))
    notify.send("📋 Flight agent — last 24 h", "\n".join(lines))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    store = Store(DB)
    missions = load_missions()

    if "--once" in sys.argv:
        only = sys.argv[sys.argv.index("--once") + 1:]
        for m in missions:
            if not only or m["id"] in only:
                flight_scan.run(m, store)
        return

    log.info("Flight agent started with %d missions: %s", len(missions), ", ".join(m["id"] for m in missions))
    notify.send("🤖 Flight agent online", "Missions: " + ", ".join(m["name"] for m in missions))
    while True:
        now = time.time()
        for m in missions:
            nxt = float(store.get(m["id"], "next_run", 0))
            if now >= nxt:
                store.set(m["id"], "next_run", now + float(m["interval_minutes"]) * 60)
                try:
                    flight_scan.run(m, store)
                except Exception:  # noqa: BLE001
                    log.exception("[%s] mission crashed", m["id"])
        if DIGEST_HOUR:
            today = datetime.now().strftime("%Y-%m-%d")
            if datetime.now().hour == int(DIGEST_HOUR) and store.get("_agent", "digest_day") != today:
                store.set("_agent", "digest_day", today)
                digest(missions, store)
        time.sleep(30)


if __name__ == "__main__":
    main()
