# Flight Agent

A small self-hosted agent that runs **missions** on a schedule. Mission #1 is to
scan the cheapest flights over a ±N-day date window and alert you to deals in Matrix (or ntfy).

```
config/missions.yaml  → what to scan (routes, dates, flex, bags, threshold)
agent/flight_scan.py  → mission logic (date grid, rotation, alerting)
agent/providers/      → google (free scraper) | serpapi (paid API)
data/agent.db         → SQLite price history + agent state
```

## Deploy (Ubuntu VPS with Docker)

```bash
scp -r flight-agent you@vps:~/        # or unzip on the VPS
cd ~/flight-agent
cp .env.example .env && nano .env     # Matrix bot token + room ID
nano config/missions.yaml             # REAL dates + alert_below thresholds
mkdir -p data && sudo chown 1000 data
docker compose run --rm flight-agent python -m agent --once yul-alg   # dry run, watch the log
docker compose up -d --build
docker compose logs -f
```

## How the scan works

- With `flex_days: 3`, a round trip has 7 × 7 = **49 date combos** per route.
- Each hourly run checks `max_queries_per_run` (12) of them and moves a cursor forward,
  so every combo is covered about every 4–5 h. The centre dates are checked first.
  The pauses between queries keep the request volume low.
- Prices include the estimated fee for `checked_bags`.
- **Deal alert**: the cheapest fare in a run is below `alert_below` *and* lower than the last
  alerted price, or the same deal is still there after `alert_cooldown_hours`.
- **Health alert**: 3 runs in a row with no fares (likely blocked by Google). Switch that
  mission to `provider: serpapi`.
- **Daily digest** at `DIGEST_HOUR` shows the best fare in the last 24 h for each mission.

## Adding a mission

Add another entry under `missions:`. Leave out `return_date` for one-way. Any default can be
overridden for one mission, e.g. `max_stops: 1` or `interval_minutes: 180`. Then run
`docker compose restart`.

## Querying history

```bash
sqlite3 data/agent.db "SELECT depart_date, return_date, MIN(price) FROM fares
  WHERE mission='yul-hkg' GROUP BY 1,2 ORDER BY 3 LIMIT 10;"
```

## Provider notes

- `google` uses [fast-flights](https://github.com/AWeirdDev/fast-flights) to read Google Flights
  directly. It's free with no key, but it is unofficial: Google can rate-limit it or change
  the page and break it. If your VPS IP is blocked, set `proxy:` on the mission.
- `serpapi` is a paid, stable API. The free plan's 250 searches/month only covers about
  one query a day per route, so raise `interval_minutes` or lower `max_queries_per_run` if you use it.
- The free Amadeus Self-Service API shut down in July 2026, so it is not used.
