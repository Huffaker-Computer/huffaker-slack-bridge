"""OAuth regression tests: unauthorized, expired, replay, isolation.

Unit-level (provider directly) complementing the HTTP integration
tests in test_mcp_http_integration.py.
"""

import asyncio
import time

from mcp.server.auth.provider import AuthorizationParams
from mcp.shared.auth import OAuthClientInformationFull
from pydantic import AnyUrl

from huffaker_slack_bridge.config import Config
from huffaker_slack_bridge.oauth import BridgeOAuthProvider


def _run(coro):
    return asyncio.run(coro)


def _provider(**overrides):
    cfg = Config(
        mcp_http_enabled=True, mcp_auth_mode="oauth",
        mcp_public_base_url="https://mcp.example.com",
        **overrides,
    )
    return BridgeOAuthProvider(cfg), cfg


def _client(client_id="client-1"):
    return OAuthClientInformationFull(
        client_id=client_id,
        client_secret="secret-1",
        redirect_uris=[AnyUrl("http://127.0.0.1:3000/callback")],
        grant_types=["authorization_code", "refresh_token"],
        response_types=["code"],
        scope="slack:bridge",
    )


def _params(challenge="challenge-value"):
    return AuthorizationParams(
        state="s1",
        scopes=["slack:bridge"],
        code_challenge=challenge,
        redirect_uri=AnyUrl("http://127.0.0.1:3000/callback"),
        redirect_uri_provided_explicitly=True,
        resource="https://mcp.example.com/mcp",
    )


def test_authorize_issues_single_use_code():
    provider, _ = _provider()
    client = _client()
    _run(provider.register_client(client))
    url = _run(provider.authorize(client, _params()))
    assert "code=" in url and "state=s1" in url
    code = url.split("code=")[1].split("&")[0]
    loaded = _run(provider.load_authorization_code(client, code))
    assert loaded is not None and loaded.code_challenge == "challenge-value"
    # Replay: second load must fail (code popped).
    assert _run(provider.load_authorization_code(client, code)) is None


def test_expired_code_rejected():
    provider, _ = _provider(mcp_oauth_code_ttl_seconds=1)
    client = _client()
    _run(provider.register_client(client))
    url = _run(provider.authorize(client, _params()))
    code = url.split("code=")[1].split("&")[0]
    time.sleep(1.2)
    assert _run(provider.load_authorization_code(client, code)) is None


def test_token_lifecycle_and_expiry():
    provider, _ = _provider(mcp_oauth_token_ttl_seconds=1)
    client = _client()
    _run(provider.register_client(client))
    url = _run(provider.authorize(client, _params()))
    code = url.split("code=")[1].split("&")[0]
    auth_code = _run(provider.load_authorization_code(client, code))
    tokens = _run(provider.exchange_authorization_code(client, auth_code))
    assert tokens.access_token and tokens.refresh_token
    loaded = _run(provider.load_access_token(tokens.access_token))
    assert loaded is not None and loaded.client_id == "client-1"
    time.sleep(1.2)
    assert _run(provider.load_access_token(tokens.access_token)) is None


def test_refresh_preserves_refresh_token_and_extends():
    provider, cfg = _provider()
    client = _client()
    _run(provider.register_client(client))
    url = _run(provider.authorize(client, _params()))
    code = url.split("code=")[1].split("&")[0]
    auth_code = _run(provider.load_authorization_code(client, code))
    tokens = _run(provider.exchange_authorization_code(client, auth_code))
    refresh = _run(provider.load_refresh_token(client, tokens.refresh_token))
    assert refresh is not None
    refreshed = _run(
        provider.exchange_refresh_token(client, refresh, ["slack:bridge"])
    )
    assert refreshed.refresh_token == tokens.refresh_token
    assert refreshed.access_token != tokens.access_token
    assert _run(provider.load_access_token(refreshed.access_token)) is not None


def test_revoked_tokens_rejected():
    provider, _ = _provider()
    client = _client()
    _run(provider.register_client(client))
    url = _run(provider.authorize(client, _params()))
    code = url.split("code=")[1].split("&")[0]
    auth_code = _run(provider.load_authorization_code(client, code))
    tokens = _run(provider.exchange_authorization_code(client, auth_code))
    access = _run(provider.load_access_token(tokens.access_token))
    _run(provider.revoke_token(access))
    assert _run(provider.load_access_token(tokens.access_token)) is None
    # Refresh token for the same grant is also revoked by token value
    # only when that value is revoked; revoking access keeps refresh.
    assert _run(provider.load_refresh_token(client, tokens.refresh_token)) is not None


def test_unknown_client_and_token_rejected():
    provider, _ = _provider()
    assert _run(provider.get_client("nope")) is None
    assert _run(provider.load_access_token("not-a-token")) is None
    assert _run(provider.load_refresh_token(_client(), "not-a-token")) is None


def test_static_manual_client_registered():
    provider, _ = _provider(
        mcp_oauth_client_id="gemini-manual",
        mcp_oauth_client_secret="manual-secret",
    )
    client = _run(provider.get_client("gemini-manual"))
    assert client is not None
    uris = [str(u) for u in client.redirect_uris]
    assert any("oauth-redirect.googleusercontent.com" in u for u in uris)


def test_config_oauth_fail_closed():
    # HTTP on + oauth + no public URL -> problem.
    cfg = Config(slack_bot_token="x", slack_app_token="y", mcp_http_enabled=True)
    assert any("MCP_PUBLIC_BASE_URL" in p for p in cfg.validate())
    # Non-loopback http -> problem.
    cfg2 = Config(
        slack_bot_token="x", slack_app_token="y", mcp_http_enabled=True,
        mcp_public_base_url="http://mcp.example.com",
    )
    assert any("https://" in p for p in cfg2.validate())
    # Half a static client -> problem.
    cfg3 = Config(
        slack_bot_token="x", slack_app_token="y", mcp_http_enabled=True,
        mcp_public_base_url="https://mcp.example.com",
        mcp_oauth_client_id="only-id",
    )
    assert any("MCP_OAUTH_CLIENT_ID" in p for p in cfg3.validate())
    # Valid oauth config -> no MCP problems.
    cfg4 = Config(
        slack_bot_token="x", slack_app_token="y", mcp_http_enabled=True,
        mcp_public_base_url="https://mcp.example.com",
    )
    assert not [p for p in cfg4.validate() if "MCP_" in p]


def test_bearer_verifier_rejects_wrong_and_expired_shape():
    from huffaker_slack_bridge.auth import BearerTokenVerifier

    verifier = BearerTokenVerifier("correct-token")
    ok = _run(verifier.verify_token("correct-token"))
    assert ok is not None and ok.client_id == "huffaker-slack-bridge-client"
    assert _run(verifier.verify_token("wrong-token")) is None
    assert _run(verifier.verify_token("")) is None
    assert _run(BearerTokenVerifier("").verify_token("anything")) is None
