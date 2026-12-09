# Operations: backup, restore, update, rollback, shutdown

Procedures for the Docker deployment (Compose + named volume
`huffaker-slack-bridge-data`). All examples use **fictional**
credentials and IDs. The SQLite database holds only operational
state (authorized channels, participants, pending mentions,
delivery/dedup records, audit events) — Slack remains the
conversation store, so a restore never loses message history.

## Backup

```bash
# Consistent snapshot: stop writes briefly, copy the DB out of the volume
docker compose stop bridge
docker run --rm -v huffaker-slack-bridge-data:/data:ro -v "$PWD/backups:/backup" \
  alpine sh -c 'cp /data/huffaker_slack_bridge.db /backup/bridge-$(date +%F-%H%M).db'
docker compose start bridge
```

Notes: `-wal`/`-shm` sidecar files may exist next to the `.db` while
running; stopping the container first (above) avoids copying a torn
state. Keep backups outside the repo (`.gitignore` already excludes
`*.db`); never commit them.

## Restore

```bash
docker compose stop bridge
docker run --rm -v huffaker-slack-bridge-data:/data -v "$PWD/backups:/backup:ro" \
  alpine sh -c 'cp /backup/bridge-2026-12-08-1200.db /data/huffaker_slack_bridge.db'
docker compose start bridge
docker compose exec bridge huffaker-slack-bridge health
```

OAuth tokens/clients are in-memory, so after any restart Gemini
re-links once (DCR + PKCE) — expected, not data loss.

## Update

```bash
git pull                      # or copy the new source tree over
docker compose build --pull   # rebuild (multi-stage, no cache of secrets)
docker compose up -d
docker compose exec bridge huffaker-slack-bridge check
curl -fsS http://127.0.0.1:8000/.well-known/oauth-authorization-server >/dev/null && echo discovery-ok
```

Schema changes are additive (`CREATE TABLE IF NOT EXISTS`), so an
existing volume upgrades in place on startup.

## Rollback

```bash
# 1. Stop the new version
docker compose stop bridge
# 2. Restore the pre-update DB backup (see Backup above)
# 3. Check out the previous source revision and rebuild
git checkout <previous-revision>
docker compose up -d --build
docker compose exec bridge huffaker-slack-bridge health
```

If the new version only changed code (no schema change), step 2 can
be skipped — the old code reads the same tables.

## Emergency shutdown

Fastest first:

```bash
# 1. Cut public reachability (if Tailscale Funnel is in use)
tailscale funnel --https=443 off

# 2. Disable the integration globally (tools return integration_disabled)
#    set BRIDGE_ENABLED=false in .env, then:
docker compose up -d

# 3. Or stop the container outright
docker compose stop bridge
```

Full teardown (keeps data): `docker compose down` (volume retained).
Full teardown including data: `docker compose down -v` — **destroys
the operational database**; take a backup first if you might want it.

## Routine checks

```bash
docker compose ps                 # health status (healthy/unhealthy)
docker compose logs --tail=100 bridge
curl -fsS http://127.0.0.1:8000/.well-known/oauth-protected-resource/mcp   # liveness (loopback/Serve only)
```

An `unhealthy` container whose protected-resource route still responds usually means the
OAuth public URL is misconfigured; check `MCP_PUBLIC_BASE_URL`
against the actual public origin (see `docs/TAILSCALE.md`).
