"""Real Streamable HTTP integration tests.

Spins up the actual FastMCP Streamable HTTP app (uvicorn, loopback,
ephemeral port) with the OAuth provider, then drives it with the
official MCP Python client over real HTTP: OAuth discovery, DCR,
PKCE authorize, token exchange, MCP initialize, tool discovery and
tool invocation. Also covers unauthenticated, expired, replayed and
revoked credential rejection. No external network, no credentials.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import secrets
import socket
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import uvicorn

from huffaker_slack_bridge.bridge import BridgeService
from huffaker_slack_bridge.config import Config
from huffaker_slack_bridge.mcp_server import TOOL_NAMES, build_mcp_server
from huffaker_slack_bridge.oauth import BridgeOAuthProvider
from huffaker_slack_bridge.slack_client import SlackClient
from huffaker_slack_bridge.storage import Storage
from tests.conftest import ALLOWED, OTHER, THREAD_TS


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()
    ).decode().rstrip("=")
    return verifier, challenge


class HttpHarness:
    def __init__(self, fake_api, *, token_ttl: int = 3600, code_ttl: int = 600):
        self.port = _free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        self.config = Config(
            slack_bot_token="xoxb-fake", slack_app_token="xapp-fake",
            slack_allowed_channels=(ALLOWED,), bot_user_id="UBOT1",
            mcp_http_enabled=True, mcp_auth_mode="oauth",
            mcp_public_base_url=self.base, mcp_http_port=self.port,
            mcp_oauth_token_ttl_seconds=token_ttl,
            mcp_oauth_code_ttl_seconds=code_ttl,
            database_path=":memory:",
        )
        self.provider = BridgeOAuthProvider(self.config)
        self.storage = Storage(":memory:")
        self.service = BridgeService(
            self.config, self.storage,
            SlackClient(api=fake_api, sleep=lambda _s: None),
        )
        self.app = build_mcp_server(
            self.service, self.config, oauth_provider=self.provider
        )
        self.starlette_app = self.app.streamable_http_app()
        self.server = uvicorn.Server(uvicorn.Config(
            self.starlette_app, host="127.0.0.1", port=self.port, log_level="error"
        ))

    async def __aenter__(self):
        self._task = asyncio.create_task(self.server.serve())
        for _ in range(50):
            await asyncio.sleep(0.1)
            if self.server.started:
                break
        return self

    async def __aexit__(self, *exc):
        self.server.should_exit = True
        try:
            await asyncio.wait_for(self._task, timeout=5)
        except (TimeoutError, asyncio.CancelledError):
            self._task.cancel()
        self.storage.close()

    async def register_client(self, client: httpx.AsyncClient) -> dict:
        resp = await client.post("/register", json={
            "client_name": "integration-test",
            "redirect_uris": ["http://127.0.0.1:3000/callback"],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "scope": "slack:bridge",
            "token_endpoint_auth_method": "client_secret_post",
        })
        assert resp.status_code == 201, resp.text
        return resp.json()

    async def authorize(self, client: httpx.AsyncClient, client_info: dict,
                        verifier: str, challenge: str) -> str:
        resp = await client.get("/authorize", params={
            "response_type": "code",
            "client_id": client_info["client_id"],
            "redirect_uri": "http://127.0.0.1:3000/callback",
            "scope": "slack:bridge",
            "state": "test-state",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "resource": f"{self.base}/mcp",
        }, follow_redirects=False)
        assert resp.status_code == 302, resp.text
        location = resp.headers["location"]
        params = parse_qs(urlparse(location).query)
        assert params.get("state") == ["test-state"]
        return params["code"][0]

    async def exchange(self, client: httpx.AsyncClient, client_info: dict,
                       code: str, verifier: str) -> httpx.Response:
        return await client.post("/token", data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": "http://127.0.0.1:3000/callback",
            "client_id": client_info["client_id"],
            "client_secret": client_info["client_secret"],
            "code_verifier": verifier,
        })

    async def get_tokens(self, client: httpx.AsyncClient) -> tuple[dict, dict]:
        client_info = await self.register_client(client)
        verifier, challenge = _pkce()
        code = await self.authorize(client, client_info, verifier, challenge)
        resp = await self.exchange(client, client_info, code, verifier)
        assert resp.status_code == 200, resp.text
        return resp.json(), client_info


@pytest.fixture()
def harness(fake_api):
    return HttpHarness(fake_api)


def _run(coro):
    return asyncio.run(coro)


async def _scenario_discovery_and_flow(h: HttpHarness):
    async with httpx.AsyncClient(base_url=h.base, timeout=10) as client:
        # Discovery metadata (Gemini-required fields).
        resp = await client.get("/.well-known/oauth-authorization-server")
        assert resp.status_code == 200
        meta = resp.json()
        assert meta["response_types_supported"] == ["code"]
        assert "authorization_code" in meta["grant_types_supported"]
        assert "refresh_token" in meta["grant_types_supported"]
        assert meta["code_challenge_methods_supported"] == ["S256"]
        assert meta["registration_endpoint"].endswith("/register")
        assert meta["authorization_endpoint"].endswith("/authorize")
        assert meta["token_endpoint"].endswith("/token")

        # Protected-resource metadata.
        resp = await client.get("/.well-known/oauth-protected-resource/mcp")
        assert resp.status_code == 200
        assert resp.json()["resource"] == f"{h.base}/mcp"

        tokens, _client_info = await h.get_tokens(client)
        assert tokens["token_type"] == "Bearer"
        assert tokens["refresh_token"]
        return tokens["access_token"]


def test_oauth_discovery_dcr_pkce_token_flow(harness):
    async def run():
        async with harness:
            await _scenario_discovery_and_flow(harness)
    _run(run())


async def _scenario_mcp_client(h: HttpHarness, access_token: str):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    headers = {"Authorization": f"Bearer {access_token}"}
    async with httpx.AsyncClient(
        base_url=h.base, timeout=10, headers=headers
    ) as http_client:
        async with streamable_http_client(
            f"{h.base}/mcp", http_client=http_client
        ) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                assert sorted(t.name for t in tools.tools) == sorted(TOOL_NAMES)
                result = await session.call_tool(
                    "read_messages", {"channel_id": ALLOWED, "limit": 2}
                )
                assert result.isError is False
                payload = json.loads(result.content[0].text)
                assert payload["channel_id"] == ALLOWED
                assert payload["count"] == 2
                # Channel isolation over HTTP: unauthorized channel is a
                # structured tool error, never data.
                denied = await session.call_tool(
                    "read_messages", {"channel_id": OTHER, "limit": 2}
                )
                denied_payload = json.loads(denied.content[0].text)
                assert denied_payload["error"] == "channel_not_authorized"
                # Thread read + write round-trip.
                thread = await session.call_tool(
                    "read_thread", {"channel_id": ALLOWED, "thread_ts": THREAD_TS}
                )
                assert json.loads(thread.content[0].text)["count"] == 2
                posted = await session.call_tool(
                    "post_message", {"channel_id": ALLOWED, "text": "via http mcp"}
                )
                assert json.loads(posted.content[0].text)["ts"]


def test_real_mcp_client_initialize_discover_invoke(harness):
    async def run():
        async with harness:
            async with httpx.AsyncClient(base_url=harness.base, timeout=10) as client:
                tokens, _ = await harness.get_tokens(client)
            await _scenario_mcp_client(harness, tokens["access_token"])
    _run(run())


async def _scenario_unauthenticated(h: HttpHarness):
    async with httpx.AsyncClient(base_url=h.base, timeout=10) as client:
        resp = await client.post("/mcp", json={
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26", "capabilities": {},
                "clientInfo": {"name": "probe", "version": "0"},
            },
        }, headers={"Accept": "application/json, text/event-stream"})
        assert resp.status_code == 401
        assert "resource_metadata" in resp.headers.get("www-authenticate", "")


def test_unauthenticated_mcp_request_rejected(harness):
    async def run():
        async with harness:
            await _scenario_unauthenticated(harness)
    _run(run())


async def _scenario_replay_and_wrong_verifier(h: HttpHarness):
    async with httpx.AsyncClient(base_url=h.base, timeout=10) as client:
        client_info = await h.register_client(client)
        verifier, challenge = _pkce()
        code = await h.authorize(client, client_info, verifier, challenge)
        # Wrong verifier -> invalid_grant, and the code is consumed.
        resp = await h.exchange(client, client_info, code, "wrong-verifier-" + "x" * 40)
        assert resp.status_code == 400
        assert resp.json()["error"] == "invalid_grant"
        # Replay with the correct verifier -> code no longer exists.
        resp = await h.exchange(client, client_info, code, verifier)
        assert resp.status_code == 400
        assert resp.json()["error"] == "invalid_grant"
        # Successful exchange, then replay the same code again.
        verifier2, challenge2 = _pkce()
        code2 = await h.authorize(client, client_info, verifier2, challenge2)
        resp = await h.exchange(client, client_info, code2, verifier2)
        assert resp.status_code == 200
        resp = await h.exchange(client, client_info, code2, verifier2)
        assert resp.status_code == 400


def test_pkce_wrong_verifier_and_code_replay_rejected(harness):
    async def run():
        async with harness:
            await _scenario_replay_and_wrong_verifier(harness)
    _run(run())


async def _scenario_refresh_and_revoke(h: HttpHarness):
    async with httpx.AsyncClient(base_url=h.base, timeout=10) as client:
        tokens, client_info = await h.get_tokens(client)
        resp = await client.post("/token", data={
            "grant_type": "refresh_token",
            "refresh_token": tokens["refresh_token"],
            "client_id": client_info["client_id"],
            "client_secret": client_info["client_secret"],
        })
        assert resp.status_code == 200, resp.text
        refreshed = resp.json()
        # Persistent Linking: same refresh token value returned.
        assert refreshed["refresh_token"] == tokens["refresh_token"]
        assert refreshed["access_token"] != tokens["access_token"]
        # Revoke the refreshed access token; MCP must then 401.
        resp = await client.post("/revoke", data={
            "token": refreshed["access_token"],
            "client_id": client_info["client_id"],
            "client_secret": client_info["client_secret"],
        })
        assert resp.status_code == 200
        resp = await client.post("/mcp", json={
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26", "capabilities": {},
                "clientInfo": {"name": "probe", "version": "0"},
            },
        }, headers={
            "Accept": "application/json, text/event-stream",
            "Authorization": f"Bearer {refreshed['access_token']}",
        })
        assert resp.status_code == 401


def test_refresh_preserves_token_and_revocation_enforced(harness):
    async def run():
        async with harness:
            await _scenario_refresh_and_revoke(harness)
    _run(run())


def test_expired_access_token_rejected(fake_api):
    async def run():
        h = HttpHarness(fake_api, token_ttl=1)
        async with h:
            async with httpx.AsyncClient(base_url=h.base, timeout=10) as client:
                tokens, _ = await h.get_tokens(client)
            await asyncio.sleep(1.2)
            async with httpx.AsyncClient(base_url=h.base, timeout=10) as client:
                resp = await client.post("/mcp", json={
                    "jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26", "capabilities": {},
                        "clientInfo": {"name": "probe", "version": "0"},
                    },
                }, headers={
                    "Accept": "application/json, text/event-stream",
                    "Authorization": f"Bearer {tokens['access_token']}",
                })
                assert resp.status_code == 401
    _run(run())


def test_expired_authorization_code_rejected(fake_api):
    async def run():
        h = HttpHarness(fake_api, code_ttl=1)
        async with h:
            async with httpx.AsyncClient(base_url=h.base, timeout=10) as client:
                client_info = await h.register_client(client)
                verifier, challenge = _pkce()
                code = await h.authorize(client, client_info, verifier, challenge)
                await asyncio.sleep(1.2)
                resp = await h.exchange(client, client_info, code, verifier)
                assert resp.status_code == 400
                assert resp.json()["error"] == "invalid_grant"
    _run(run())
