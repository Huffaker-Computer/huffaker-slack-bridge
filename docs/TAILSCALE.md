# Tailscale deployment (Serve vs Funnel)

Recommended zero-cost public HTTPS path for Gemini Chat: run the
bridge in Docker bound to host loopback, then expose it with
**Tailscale Funnel** from the host. This document is configuration
guidance only — nothing here activates Funnel, modifies an existing
Tailscale installation, or exposes a live service. Every command is
run by the operator, on the operator's host, with the operator's
Tailscale account.

Verified against official Tailscale documentation (Jan 2026):
<https://tailscale.com/docs/features/tailscale-funnel> and
<https://tailscale.com/docs/features/tailscale-serve>.

## Serve (private) vs Funnel (public)

| | Tailscale Serve | Tailscale Funnel |
| --- | --- | --- |
| Reachable from | Devices/users **in your tailnet only** | **Anyone on the public internet** |
| Identity headers | Yes (`Tailscale-User-Login`, …) for tailnet traffic | No — public traffic carries no identity |
| Use for this bridge | Diagnostics, local MCP clients on your tailnet | Gemini Chat (needs public HTTPS) |
| Ports | Any (HTTPS certs required) | **443, 8443, or 10000 only** |
| TLS | Terminated by Tailscale, valid cert for `*.ts.net` name | Same; TLS-only, end-to-end encrypted via relay |

Critical rule from Tailscale: **the same port cannot be Serve and
Funnel at once.** If the last command for a port was `serve`, it is
completely private; if it was `funnel`, it is completely public.
Use different ports for the private diagnostic path and the public
MCP path (see route scoping below).

Gemini Chat cannot join your tailnet, so Gemini needs **Funnel**.
Serve alone is not sufficient for Gemini — but Serve is the right
tool for private/admin access to the same bridge.

## Funnel eligibility and limitations (verified)

- Tailscale **v1.38.3 or later**; available on **all plans**;
  currently in **beta**.
- Requires **MagicDNS** enabled and **HTTPS certificates** enabled
  for the tailnet (the CLI flow provisions these and prompts for
  approval in a web UI).
- Requires a **`funnel` node attribute** in the tailnet policy file
  (`nodeAttrs` targeting e.g. `autogroup:member`). The CLI adds this
  automatically on first enable; Owners/Admins can restrict it.
- DNS names are restricted to your tailnet domain
  (`<device>.<tailnet>.ts.net`).
- **Ports 443, 8443, 10000 only** for the public Funnel listener.
  Your bridge keeps listening on loopback `:8000`; Funnel proxies
  `https://<device>.<tailnet>.ts.net:443/` → `http://127.0.0.1:8000/`.
- **TLS-only**; traffic is subject to **non-configurable bandwidth
  limits** (fine for MCP JSON-RPC; do not stream bulk data).
- Only platforms that can run the Tailscale CLI; on macOS, port
  forwarding works with the App Store / Standalone system-extension
  variants (file/directory serving needs the open-source variant).
- Public DNS propagation can take up to ~10 minutes.
- Beware Let's Encrypt rate limits if you repeatedly request new
  certificates (possible ~34h lockout) — enable once, leave it on.

## Recommended host-level configuration

Assumes Docker Compose from this repo (bridge on `127.0.0.1:8000`,
OAuth mode). Run on the Docker host:

```bash
# 1. Bridge (loopback only — never bind 0.0.0.0 on the host)
#    .env: MCP_HTTP_ENABLED=true, MCP_AUTH_MODE=oauth,
#          MCP_PUBLIC_BASE_URL=https://<device>.<tailnet>.ts.net
docker compose up -d --build

# 2. Private diagnostics via Serve (tailnet only, different port)
tailscale serve --bg --https=8443 http://127.0.0.1:8000
#    -> https://<device>.<tailnet>.ts.net:8443/.well-known/oauth-protected-resource/mcp  (tailnet only)

# 3. Public MCP + OAuth via Funnel (port 443)
tailscale funnel --bg --https=443 http://127.0.0.1:8000
#    -> https://<device>.<tailnet>.ts.net/mcp  (public, OAuth-protected)
```

Notes:

- `--bg` runs it in the background; drop it to run in the foreground
  and see status. `tailscale funnel status` / `tailscale serve status`
  show current mappings.
- Set `MCP_PUBLIC_BASE_URL=https://<device>.<tailnet>.ts.net`
  (no port suffix for 443) **before** starting the bridge, so OAuth
  issuer/resource URLs match the public origin Gemini will use.
- The bridge container itself never runs Tailscale and never needs
  `NET_ADMIN` — Funnel/Serve run on the host and proxy to loopback.

## Route scoping: what Funnel exposes

Funnel proxies the whole loopback port, so the bridge's own
authentication is the boundary. Routes on the MCP HTTP app:

| Route | Public via Funnel? | Auth |
| --- | --- | --- |
| `/mcp` | **Yes — required by Gemini** | OAuth bearer (401 unauthenticated) |
| `/.well-known/oauth-authorization-server` | Yes — required for discovery | Public by design (metadata only) |
| `/.well-known/oauth-protected-resource/mcp` | Yes — required for discovery | Public by design (metadata only) |
| `/authorize`, `/token`, `/register`, `/revoke` | Yes — required for the OAuth flow | PKCE + client secret; codes single-use |
| `/healthz` | **Not registered by default** (`MCP_HEALTHZ_ENABLED=true` opts in for loopback/Serve-only deployments) | None (liveness only, no data) |

`/healthz` is **not registered unless `MCP_HEALTHZ_ENABLED=true`**,
and even then it returns only `{"status": "ok"}` — no config,
channels, or credentials. The public listener's route inventory is
allowlist-tested (`PUBLIC_HTTP_PATHS` in `mcp_server.py`): only
`/mcp` and the OAuth routes above may exist on it. Diagnostics
belong on the private Serve port (8443 above), not the public
Funnel port. There is no admin/debug route on the MCP app; the
FastAPI `/health` + `/slack/events` app (`http_app.py`) is a
separate optional process and should stay loopback/Serve-only if
you run it.

## Disable public access immediately

Fastest first (any one of these cuts public reachability):

```bash
# 1. Stop the Funnel listener (public access ends now)
tailscale funnel --https=443 off
#    or reset all Funnel config:  tailscale funnel reset

# 2. And/or stop the bridge container
docker compose stop bridge

# 3. And/or flip the global kill switch (tools return integration_disabled)
#    set BRIDGE_ENABLED=false in .env, then: docker compose up -d
```

To also remove the private Serve mapping:
`tailscale serve --https=8443 off` (or `tailscale serve reset`).
To fully disable Funnel for the tailnet, remove the `funnel` node
attribute in the admin console policy file. Re-enabling later is
the same `tailscale funnel` command from step 3 above.

## Non-Tailscale operators

Everything except this page's Funnel steps works unchanged with any
HTTPS terminator in front of `127.0.0.1:8000` (Caddy, Traefik,
Cloudflare Tunnel, ngrok, a VPS reverse proxy): set
`MCP_PUBLIC_BASE_URL` to the public origin and keep the container
loopback-bound. See `docs/DEPLOYMENT.md`.
