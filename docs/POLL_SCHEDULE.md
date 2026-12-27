# SEC poll schedule

`f8-screener` queries EDGAR three times a day:

| Run | America/New_York | EST (winter) | EDT (summer) |
| --- | --- | --- | --- |
| Morning | 09:00 | 14:00 UTC | 13:00 UTC |
| Midday | 12:00 | 17:00 UTC | 16:00 UTC |
| Evening | 18:00 | 23:00 UTC | 22:00 UTC |

The clocks are IANA `America/New_York` wall times. `zoneinfo` applies the US
Eastern daylight-saving transition, so the same three lines stay correct when
the offset flips between UTC−5 and UTC−4. The runs happen every day, including
weekends.

## The server timezone is not the poll clock

The Hetzner host's local timezone does **not** decide when SEC is queried.
`journalctl` prints timestamps in the host zone (often `UTC` on a stock
Hetzner image; confirm with `timedatectl`). Do not edit `09:00,12:00,18:00`
to "make them local", and do not set the host to `America/New_York` for the
poller's sake.

`F13F_HEARTBEAT_HOUR` (default 8) is also a wall hour in `F13F_POLL_TIMEZONE`,
so the daily proof-of-life message goes out at 08:00 New York, before the
morning run. It usually describes the previous day's three cycles. It is off on
the server (`F13F_ENABLE_HEARTBEAT=false`); `/refresh` still sends it on request.

## Where to change it

`deploy/f8-poll.env` is loaded by both `f8-screener.service` and
`f8-heartbeat.service`:

```
F13F_POLL_TIMES=09:00,12:00,18:00
F13F_POLL_TIMEZONE=America/New_York
F13F_POLL_GRACE_MINUTES=45
F13F_LIVENESS_INTERVAL_SECONDS=300
F13F_HEALTH_STALE_MINUTES=30
F13F_ENABLE_HEARTBEAT=false
F13F_HEARTBEAT_HOUR=8
```

After editing the file on the server:

```bash
sudo systemctl restart f8-screener
```

The reporter is a oneshot timer and reads the file on its next fire. No
`daemon-reload` is required for an env-file edit. `daemon-reload` is required
when the unit files themselves change. `F13F_POLL_INTERVAL_SECONDS` is ignored.

`F13F_LIVENESS_INTERVAL_SECONDS` must stay shorter than
`F13F_HEALTH_STALE_MINUTES`. The process refuses to start otherwise: a
liveness beat slower than the dead-poller window would alarm on every gap.

## What the process does between runs

The service stays up (`Type=simple`, `Restart=always`). Between slots it
sleeps and rewrites `health.json` every `F13F_LIVENESS_INTERVAL_SECONDS`
(default 5 minutes). That beat is how `f8-heartbeat` tells a scheduled gap
from a crash.

- Startup runs one pass immediately when the current slot has not been
  attempted yet (catch-up after a reboot). If this slot already finished, it
  waits.
- A pass that raises, or that cannot read SEC, is not retried until the next
  slot. `Restart=always` does not turn a failure into a 15-second loop.
- `/start` on Telegram still forces one immediate pass. `/stop` pauses new
  passes; the process keeps heartbeating, and a skipped slot raises a
  missed-run alarm after the grace period.

SEC queries, DuckDB holdings writes, SQLite alert state, and the Telegram
alert / digest rules are unchanged.

## Dead-poller alarm

`f8-heartbeat.timer` still runs every 10 minutes. It no longer treats "no SEC
cycle for 30 minutes" as death.

| Condition | Alarm |
| --- | --- |
| `alive_at` older than `F13F_HEALTH_STALE_MINUTES` (default 30) | Process dead or hung (`Screener silenzioso`) |
| Slot start plus `F13F_POLL_GRACE_MINUTES` (default 45) with no finished run, process still heartbeating | Missed run (`Corsa mancata`) |
| Latest finished run could not read SEC | `SEC non raggiungibile` |
| Latest finished run raised | `Corsa fallita` (next try is the next slot) |
| Waiting for the next slot, liveness fresh, last slot succeeded | No alarm |

## Behaviour differences from the 120-second loop

A filing is seen at the next run, not within two minutes of EDGAR publishing it.

- After 18:00 New York, the next look is 09:00 the next morning (about 15 hours).
- Between 09:00 and 12:00 the wait is up to 3 hours.
- Between 12:00 and 18:00 the wait is up to 6 hours.
- During a filing wave the digest still waits `F13F_DIGEST_MIN_AGE_MINUTES`
  (default 45) after the poll queues the alerts, unless the queue hits
  `F13F_DIGEST_MAX_PENDING`.
- Outside a wave, a single filing is sent when that poll runs.

## Deploy

Do this on the Hetzner host (`root@77.42.70.26`) after `origin/main` contains
the schedule commit. It restarts the poller. It does not rebuild the database.

```bash
ssh root@77.42.70.26
cd /opt/F8_F13Screener
git fetch origin main
git checkout main
git pull --ff-only origin main
sed -i 's/\r$//' deploy/f8-screener.service deploy/f8-api.service deploy/f8-web.service deploy/f8-heartbeat.service deploy/f8-heartbeat.timer deploy/f8-poll.env
cp deploy/f8-screener.service deploy/f8-api.service deploy/f8-web.service deploy/f8-heartbeat.service deploy/f8-heartbeat.timer /etc/systemd/system/
systemctl daemon-reload
systemctl restart f8-screener
systemctl enable --now f8-heartbeat.timer
timedatectl
systemctl status f8-screener --no-pager
journalctl -u f8-screener -n 40 --no-pager
```

From a clean checkout of `main` on a machine that can SSH to the VPS, the
same restart is `bash deploy/deploy.sh --skip-push` (that script also runs
the test suite unless `--skip-tests` is set).

The first log lines should name the three clocks and `America/New_York`. A
line `Prossima corsa: ... EDT` or `... EST` means the sleeper is waiting for
that New York slot. `timedatectl` showing `UTC` or `Europe/Berlin` is expected
and does not change the schedule.
