import asyncio
import json

from huffaker_slack_bridge.config import Config
from huffaker_slack_bridge.mcp_server import TOOL_NAMES, build_mcp_server
from tests.conftest import ALLOWED, OTHER, THREAD_TS


def _run(coro):
    return asyncio.run(coro)


def test_tool_discovery(service, config):
    app = build_mcp_server(service, config)
    tools = _run(app.list_tools())
    names = sorted(t.name for t in tools)
    assert names == sorted(TOOL_NAMES)


def test_tool_schemas(service, config):
    app = build_mcp_server(service, config)
    tools = {t.name: t for t in _run(app.list_tools())}
    read_schema = tools["read_messages"].inputSchema
    assert "channel_id" in read_schema["properties"]
    assert "channel_id" in read_schema["required"]
    post_schema = tools["post_message"].inputSchema
    assert "text" in post_schema["properties"]
    reply_schema = tools["reply_to_thread"].inputSchema
    assert "thread_ts" in reply_schema["properties"]


def _call_text(app, name, args):
    result = _run(app.call_tool(name, args))
    # FastMCP returns (content, structured) or content list depending on version.
    if isinstance(result, tuple):
        content, structured = result
        if structured is not None:
            return structured
        result = content
    first = result[0]
    return json.loads(first.text)


def test_mcp_read_and_post_exchange(service, config, fake_api):
    app = build_mcp_server(service, config)
    read = _call_text(app, "read_messages", {"channel_id": ALLOWED, "limit": 5})
    assert read["count"] == 2
    posted = _call_text(app, "post_message", {"channel_id": ALLOWED, "text": "via MCP"})
    assert posted["ts"]
    assert fake_api.posted[-1]["text"] == "via MCP"
    thread = _call_text(app, "read_thread", {"channel_id": ALLOWED, "thread_ts": THREAD_TS})
    assert thread["count"] == 2


def test_mcp_unauthorized_returns_structured_error(service, config):
    app = build_mcp_server(service, config)
    result = _call_text(app, "read_messages", {"channel_id": OTHER})
    assert result["error"] == "channel_not_authorized"


def test_mcp_all_tools_callable(service, config):
    app = build_mcp_server(service, config)
    assert _call_text(app, "list_channels", {})["count"] == 1
    assert _call_text(app, "search_messages", {"query": "hello"})["count"] >= 0
    assert _call_text(app, "get_pending_mentions", {})["count"] == 0
    assert _call_text(app, "get_participants", {})["count"] >= 1
    reply = _call_text(app, "reply_to_thread",
                       {"channel_id": ALLOWED, "thread_ts": THREAD_TS, "text": "in thread"})
    assert reply["thread_ts"] == THREAD_TS


def test_http_transport_refused_without_token(config):
    from huffaker_slack_bridge.mcp_server import run_server

    cfg = Config(
        slack_bot_token="x", slack_app_token="y",
        mcp_http_enabled=True, mcp_bearer_token="",
        database_path=":memory:",
    )
    assert run_server(cfg, transport="http") == 2
