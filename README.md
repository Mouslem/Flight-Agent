# Flight Agent

A small self-hosted agent that runs **missions** on a schedule. Mission #1 is to
scan the cheapest flights over a ±N-day date window and alert you to deals in a Matrix room
(or with ntfy).

```
config/missions.yaml  → what to scan (routes, dates, flex, bags, threshold)
agent/flight_scan.py  → mission logic (date grid, rotation, alerting)
agent/providers/      → google (free scraper) | serpapi (paid API)
agent/notify.py       → Matrix / ntfy alerts
data/agent.db         → SQLite price history + agent state
```

---

## 1. Matrix bot setup (one time)

The agent posts as its own bot user, so your personal login is never used.
The examples assume Synapse runs in Docker as container `matrix-synapse-1`, with its
config folder mounted at `/data`.

### 1.1 Create the bot user

```bash
docker exec -it matrix-synapse-1 register_new_matrix_user \
  -c /data/homeserver.yaml -u flightbot --no-admin http://localhost:8008
```

- Use `docker exec` with the **container** name (`docker ps`). This works from any folder.
  `docker compose exec` needs the **service** name and must run in the compose folder;
  otherwise it fails with "no configuration file provided".
- `-c` takes the path **inside the container** (`/data/...`), not the host path.
  To check the mount:
  `docker inspect matrix-synapse-1 --format '{{range .Mounts}}{{.Source}} -> {{.Destination}}{{"\n"}}{{end}}'`
- This uses the `registration_shared_secret` in `homeserver.yaml`, so it works even with
  public registration turned off. If that key is missing, add
  `registration_shared_secret: "<openssl rand -hex 32>"` and restart Synapse.

### 1.2 Get the bot's access token

```bash
HS=https://chatwithmous.run.place
read -s -p "flightbot password: " PW; echo

curl -s -XPOST $HS/_matrix/client/v3/login -H 'Content-Type: application/json' \
  -d "{\"type\":\"m.login.password\",\"identifier\":{\"type\":\"m.id.user\",\"user\":\"flightbot\"},\"password\":\"$PW\",\"initial_device_display_name\":\"flight-agent\"}"

TOKEN='paste_access_token_here'
```

If you get HTML or a 404, `$HS` is not where `/_matrix` is served. Use the URL that Element uses.

### 1.3 Create the room (in Element, as yourself)

- Click **+ → New room**, name it e.g. "Flight deals", and make it private.
- **Turn off "Enable end-to-end encryption".** The agent sends plain messages, and
  encryption can't be turned off later.
- Invite `@flightbot:chatwithmous.run.place`.
- Copy the room ID from **Room settings → Advanced**.

> **Room IDs:** newer rooms (version 12) have no `:server` suffix, e.g.
> `!5pzSr43...Gq_FU8`. Use the ID exactly as Element shows it. **Never add
> `:yourdomain` to it**, or you get `403 Forbidden`.

### 1.4 Make the bot join, then test from the VPS

```bash
ROOM='!xxxxxxxx'   # exactly as shown in Element
ROOM_ENC=$(python3 -c "import urllib.parse,sys;print(urllib.parse.quote(sys.argv[1],safe=''))" "$ROOM")

# token belongs to flightbot?  → {"user_id":"@flightbot:..."}
curl -s "$HS/_matrix/client/v3/account/whoami" -H "Authorization: Bearer $TOKEN"; echo

# join (harmless if already joined)  → {"room_id":"!..."}
curl -s -XPOST "$HS/_matrix/client/v3/join/$ROOM_ENC" -H "Authorization: Bearer $TOKEN"; echo

# send a test message  → {"event_id":"$..."} and it appears in Element
curl -s -XPUT "$HS/_matrix/client/v3/rooms/$ROOM_ENC/send/m.room.message/test$(date +%s)" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"msgtype":"m.text","body":"hello from flightbot ✈️"}'; echo
```

| Error | Meaning |
|---|---|
| `M_UNKNOWN_TOKEN` | Token is wrong or expired. Run the login step again. |
| `M_FORBIDDEN` / 403 | The bot isn't in the room, or the room ID is wrong (e.g. a `:domain` was added). |
| HTML / 404 | Wrong homeserver URL. |

---

## 2. Configure

### 2.1 `.env`

```bash
cp .env.example .env && chmod 600 .env   # the token is the bot's password
nano .env
```

```
MATRIX_HOMESERVER=https://chatwithmous.run.place
MATRIX_TOKEN=syt_xxxxxxxxxxxxxxxx
MATRIX_ROOM_ID=!xxxxxxxx
DIGEST_HOUR=8
TZ=America/Toronto
```

Formatting rules:
- **No quotes needed.** Compose strips them anyway.
- **No spaces around `=`**, and no comment on the same line as a value.
- Use the room ID **decoded**, starting with `!`, not the `%21...` URL form. The agent encodes
  it itself, so the encoded form would be encoded twice.
- `!` is safe because Compose doesn't read the file through bash. Only quote it if you ever
  `source .env` in a shell.
- Check what the container will see: `docker compose config | grep MATRIX`

### 2.2 `config/missions.yaml`

Set real `depart_date`, `return_date` and `alert_below` (CAD, round-trip total) for each mission.
Leave out `return_date` for a one-way trip. Any value in `defaults` can be overridden per mission.

---

## 3. First run (dry run)

```bash
mkdir -p data && chown 1000 data
docker compose build
docker compose run --rm flight-agent python -m agent --once yul-alg
```

When it works, the output looks like this:
```
INFO primp: response: https://www.google.com/travel/flights?... 200
INFO agent.flight_scan: [yul-alg] 2026-12-14 → 2027-01-05: 5 options, cheapest 2115 CAD (Air Canada, Lufthansa)
INFO agent.flight_scan: [yul-alg] run done: 12 combos (grid 49), 0 errors, best=2115
```
If a fare is below `alert_below`, a deal message also arrives in the Matrix room.
`Matrix send failed` in the log means: see section 1.4.

---

## 4. Run it permanently (no cron needed)

```bash
docker compose up -d
docker compose logs -f      # Ctrl+C stops watching; the agent keeps running
```

**How it runs:**
- **Scheduling:** the agent has its own scheduler. Every 30 s it checks each mission's
  `next_run`. With `interval_minutes: 60`, each route is scanned once an hour; set a
  different interval per mission if you want one.
- **Restarts:** `restart: unless-stopped` brings it back after a crash or a VPS reboot, as long as
  Docker starts at boot (`systemctl is-enabled docker` → `enabled`).
- **Saved state:** the date rotation, alert history and price history are in `data/agent.db`, so a
  restart continues where it left off.
- **Messages:** "🤖 Flight agent online" on start, deal alerts, and a daily digest at `DIGEST_HOUR`.

Cron would also work, but you'd lose the daily digest, so the long-running container is the
simpler option:
`0 * * * * cd /home/mous/Flight-Agent && docker compose run --rm flight-agent python -m agent --once`

### Day-to-day commands

```bash
docker compose ps                       # is it running?
docker compose logs --since 2h          # recent scans
docker compose restart                  # after editing config/missions.yaml or .env
docker compose up -d --build            # after changing the code or requirements.txt
docker compose down                     # stop it
docker compose run --rm flight-agent python -m agent --once yul-hkg   # one manual scan
rm -f data/agent.db                     # reset all history/state (stop the agent first)
```

---

## How the scan works

- With `flex_days: 3`, a round trip has 7 × 7 = **49 date combos** per route.
- Each run checks `max_queries_per_run` (12) of them and moves a cursor forward,
  so every combo is covered about every 4–5 h. The centre dates are checked first.
  The pauses between queries (4–10 s) keep the request volume low.
- Prices are the **round-trip total** and include the estimated fee for `checked_bags`.
  The `Route` line in alerts shows the outbound legs only.
- **Deal alert**: the cheapest fare in a run is below `alert_below` *and* lower than the last
  alerted price, or the same deal is still there after `alert_cooldown_hours`.
  An alert is only recorded once Matrix/ntfy accepted it, so a failed send is retried next run.
- **Health alert**: 3 runs in a row with no fares (likely blocked by Google). Switch that
  mission to `provider: serpapi`.
- **Daily digest** at `DIGEST_HOUR` shows the best fare in the last 24 h for each mission.

## Querying history

```bash
sqlite3 data/agent.db "SELECT depart_date, return_date, MIN(price) FROM fares
  WHERE mission='yul-alg' GROUP BY 1,2 ORDER BY 3 LIMIT 10;"
```
(`apt install sqlite3` on the host if needed.)

## Troubleshooting

| Symptom | Fix |
|---|---|
| `ModuleNotFoundError: typing_extensions` | `fast-flights` doesn't declare this dependency; it's in `requirements.txt` now. Run `docker compose build`. |
| `Matrix send failed: 403 Forbidden` | Wrong room ID (no `:domain` suffix for v12 rooms) or the bot hasn't joined. See 1.3 / 1.4. |
| `no configuration file provided` | Run `docker compose` from the folder that has `docker-compose.yml`. |
| Every query returns 0 options | Google is blocking the VPS IP or changed its page. Set `proxy:` or use `provider: serpapi`. |

## Provider notes

- `google` uses [fast-flights](https://github.com/AWeirdDev/fast-flights) to read Google Flights
  directly. It's free with no key, but it is unofficial: Google can rate-limit it or change
  the page and break it. If your VPS IP is blocked, set `proxy:` on the mission.
- `serpapi` is a paid, stable API. The free plan's 250 searches/month only covers about
  one query a day per route, so raise `interval_minutes` or lower `max_queries_per_run` if you use it.
- The free Amadeus Self-Service API shut down in July 2026, so it is not used.
