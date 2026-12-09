# Troubleshooting

## `missing required environment variable(s): SLACK_BOT_TOKEN, SLACK_APP_TOKEN`

Copy `.env.example` to `.env` (or export the variables) and fill in
the bot token (`xoxb-…`) and app-level token (`xapp-…`) from your
Slack app. See `docs/SLACK_SETUP.md`.

## `channel_not_authorized`

The channel ID is not in `SLACK_ALLOWED_CHANNELS` (and not recorded
as authorized in the local database). Add the channel ID, and make
sure the bot is invited to the channel (`/invite @Gemini Bridge`).

## `integration_disabled`

`BRIDGE_ENABLED=false` is set. Unset it or set it to `true` to
re-enable the bridge. This is the global kill switch.

## `search_unavailable`

Your bot lacks the `search:read` scope (not requested by default).
Use `read_messages` / `read_thread`, or add `search:read` to the
Slack manifest and reinstall the app if your workspace allows it.

## `slack_rate_limited` / `rate_limited_local`

Slack (or the bridge's local limiter) asked you to slow down. Wait
for the retry hint, reduce `BRIDGE_MAX_CONTEXT_MESSAGES`, and avoid
burst posting (Slack allows ~1 message/sec/channel).

## `text_too_long`

Posts are capped at `BRIDGE_MAX_MESSAGE_CHARS` (default 4,000, the
Slack-recommended maximum). Split long responses across messages or
a thread.

## Gemini Chat cannot connect to the MCP server

Check, in order:

1. The URL is public **HTTPS** and ends in `/mcp` (Streamable HTTP).
   Localhost/stdio URLs are unreachable from Gemini Chat.
2. The OAuth 2.0 / Dynamic Client Registration handshake completes
   (see `docs/GEMINI_MCP_SETUP.md` — this is an operator-supplied
   requirement; the bridge's HTTP transport stays disabled until
   `MCP_HTTP_ENABLED=true` and `MCP_BEARER_TOKEN` are set).
3. You are signed in to Gemini with a **personal** Google Account
   (18+, US, History on). Work/school accounts cannot connect
   custom apps.
4. Write tools (`post_message`, `reply_to_thread`) require manual
   confirmation in Gemini — approve the prompt.

## Duplicate messages in Slack

Writes are idempotent: retrying with the same `idempotency_key`
(or identical channel/thread/text) returns the original message
`ts` with `"duplicate": true` instead of posting again. If you see
true duplicates, check that callers are not generating fresh keys
per retry.

## Bot appears to ignore mentions

Pending mentions are recorded only for channels in the allow-list
and only when `SLACK_BOT_USER_ID` is set to the bot's user ID.
Messages from the bot itself are suppressed by design (loop
prevention). Use `get_pending_mentions` to inspect what was
recorded. Remember: nothing auto-replies — a human must ask Gemini
in chat to respond.
