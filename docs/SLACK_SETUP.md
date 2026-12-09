# Slack application setup

Slack is the user interface for this bridge. There is no separate
chat application: humans talk in Slack, Gemini Chat talks through
MCP, and the bridge publishes Gemini's replies back into Slack.

## 1. Create the app from the manifest

1. Go to <https://api.slack.com/apps> → **Create New App** →
   **From a manifest**.
2. Pick your workspace, paste [`slack-app-manifest.yaml`](../slack-app-manifest.yaml),
   and create the app.
3. The manifest requests the minimum scopes the bridge needs:
   `channels:read`, `groups:read`, `channels:history`,
   `groups:history`, `chat:write`, `chat:write.public`, `users:read`,
   `app_mentions:read`, `connections:write` (Socket Mode).
   `search:read` is deliberately **not** requested — see
   "Search limitation" below.

## 2. Enable Socket Mode and install

1. **Socket Mode** → enable it, generate an **app-level token**
   (`xapp-…`) with the `connections:write` scope. This lets the
   bridge receive events over an outbound WebSocket — no public
   webhook URL is required for event intake.
2. **OAuth & Permissions** → **Install to Workspace** → allow.
3. Copy the **Bot User OAuth Token** (`xoxb-…`).
4. Invite the bot to every channel it should access:
   `/invite @Gemini Bridge` (private channels included). The bot
   cannot read or post in channels it has not joined (except public
   channels via `chat:write.public` posting).

## 3. Configure the bridge

```bash
cp .env.example .env
```

Set at least:

| Variable | Value |
| --- | --- |
| `SLACK_BOT_TOKEN` | `xoxb-…` from step 2 |
| `SLACK_APP_TOKEN` | `xapp-…` from step 1 |
| `SLACK_ALLOWED_CHANNELS` | Comma-separated channel IDs, e.g. `C0123ABC,C0456DEF` |
| `SLACK_ALLOWED_WORKSPACES` | Optional workspace/team ID allow-list |
| `SLACK_BOT_USER_ID` | The bot's user ID (enables bot-loop prevention) |
| `SLACK_SIGNING_SECRET` | Only if you use the HTTP Events webhook |

Find channel IDs by right-clicking a channel in Slack →
**Copy link** (the ID is the last path segment), or via the
`list_channels` MCP tool once configured. Nothing about any specific
workspace is hardcoded in this project — every identity is yours to
configure.

## 4. Verify

```bash
huffaker-slack-bridge check
huffaker-slack-bridge health
```

Then, from an MCP client, call `list_channels` and `read_messages`
for an allowed channel.

## Search limitation

`search.messages` requires the `search:read` scope, which many
workspaces restrict. This bridge does not request it by default.
Without it, the `search_messages` tool returns a structured
`search_unavailable` error; use `read_messages` / `read_thread`
instead. If your workspace grants `search:read`, add it to the
manifest scopes and reinstall the app.

## Rate limits

Slack limits Web API methods per workspace/app (most methods are
Tier 2, ~20+/min; `chat.postMessage` ≈ 1 msg/sec/channel; new
non-Marketplace apps may see 1 req/min on history methods). The
bridge honors `Retry-After` with bounded backoff and caps context
retrieval (`BRIDGE_MAX_CONTEXT_MESSAGES`, default 50). Keep message
text ≤ 4,000 characters.

## Free plan

Custom apps, bot tokens, and Socket Mode work on Slack's Free plan.
Plan-dependent features (such as search availability) are handled
gracefully as described above.
