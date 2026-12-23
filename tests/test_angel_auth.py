"""P2 Angel One login/TOTP contract. Offline synthetic transport only."""
import base64
import datetime as dt
import hashlib
import hmac
import struct
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from stock_intel.market_data import ProviderUnavailable

LOGIN_URL = (
    "https://apiconnect.angelone.in/rest/auth/angelbroking/"
    "user/v1/loginByPassword"
)
NOW = dt.datetime.fromtimestamp(59, tz=dt.timezone.utc)
ENV = {
    "ANGELONE_API_KEY": "synthetic-api-key",
    "ANGELONE_CLIENT_CODE": "SYNTHETIC-CLIENT",
    "ANGELONE_MPIN": "1234",
    "ANGELONE_TOTP_SECRET": "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ",
    "ANGELONE_CLIENT_LOCAL_IP": "192.0.2.10",
    "ANGELONE_CLIENT_PUBLIC_IP": "198.51.100.10",
    "ANGELONE_MAC_ADDRESS": "02:00:00:00:00:01",
}


def independent_totp(secret, timestamp, digits=6, period=30):
    """Independent RFC 6238 test oracle; never uses production helpers."""
    key = base64.b32decode(secret + "=" * ((8 - len(secret) % 8) % 8))
    counter = int(timestamp // period)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % (10 ** digits)).zfill(digits)


class FakeLoginTransport:
    def __init__(self, response=None):
        self.calls = []
        self.response = response if response is not None else {
            "status": True,
            "message": "SUCCESS",
            "errorcode": "",
            "data": {
                "jwtToken": "synthetic-jwt-token",
                "refreshToken": "synthetic-refresh-token",
                "feedToken": "synthetic-feed-token",
            },
        }

    def __call__(self, method, url, *, headers, json_body=None, timeout=20):
        self.calls.append((method, url, dict(headers), json_body, timeout))
        if url == LOGIN_URL:
            return self.response
        raise AssertionError("unexpected endpoint in P2 auth test: " + url)


def make_provider(fake, env=ENV):
    from stock_intel.angel_provider import AngelProvider
    with patch.dict("os.environ", env, clear=True):
        return AngelProvider(transport=fake, now=lambda: NOW)


def authenticate(provider=None, credential_ref="local-vault", env=ENV, *, transport=None):
    # Login secrets are intentionally read at authenticate() time, not
    # retained on the provider constructed above. A transport-only call
    # constructs the provider under the same explicit synthetic environment.
    if transport is not None:
        provider = make_provider(transport, env=env)
    if provider is None:
        raise TypeError("provider or transport is required")
    with patch.dict("os.environ", env, clear=True):
        provider.authenticate(credential_ref)
    return provider


def test_01_provider_can_be_constructed_without_pre_minted_jwt():
    fake = FakeLoginTransport()
    provider = make_provider(fake)
    assert provider.name == "angelone"
    assert fake.calls == []


def test_02_login_mints_totp_and_posts_expected_read_only_auth_request():
    fake = FakeLoginTransport()
    provider = make_provider(fake)
    authenticate(provider, "local-vault")
    assert len(fake.calls) == 1
    method, url, headers, body, _ = fake.calls[0]
    assert method == "POST" and url == LOGIN_URL
    assert headers["X-PrivateKey"] == ENV["ANGELONE_API_KEY"]
    assert body["clientcode"] == ENV["ANGELONE_CLIENT_CODE"]
    assert body["password"] == ENV["ANGELONE_MPIN"]
    assert body["totp"] == independent_totp(
        ENV["ANGELONE_TOTP_SECRET"], NOW.timestamp()
    )
    assert len(body["totp"]) == 6


def test_03_minted_jwt_is_used_by_provider_without_exposing_token():
    fake = FakeLoginTransport()
    provider = make_provider(fake)
    authenticate(provider, "local-vault")
    assert provider._headers()["Authorization"] == "Bearer synthetic-jwt-token"
    assert "synthetic-jwt-token" not in repr(provider)
    assert "synthetic-refresh-token" not in repr(provider)


def test_04_missing_totp_secret_fails_before_network():
    fake = FakeLoginTransport()
    env = {key: value for key, value in ENV.items()
           if key != "ANGELONE_TOTP_SECRET"}
    try:
        make_provider(fake, env=env)
        raise AssertionError("missing TOTP secret must fail closed")
    except ProviderUnavailable as exc:
        assert "ANGELONE_TOTP_SECRET" in str(exc)
    assert fake.calls == []


def test_05_missing_client_code_or_mpin_fails_before_network():
    for missing in ("ANGELONE_CLIENT_CODE", "ANGELONE_MPIN"):
        fake = FakeLoginTransport()
        env = {key: value for key, value in ENV.items() if key != missing}
        try:
            make_provider(fake, env=env)
            raise AssertionError(f"missing {missing} must fail closed")
        except ProviderUnavailable as exc:
            assert missing in str(exc)
        assert fake.calls == []


def test_06_failed_login_is_unavailable_and_does_not_leak_provider_message():
    fake = FakeLoginTransport({
        "status": False, "message": "synthetic auth denied",
        "errorcode": "AB1010", "data": None,
    })
    provider = make_provider(fake)
    try:
        authenticate(provider, "local-vault")
        raise AssertionError("rejected login must fail closed")
    except ProviderUnavailable as exc:
        assert "UNAVAILABLE" in str(exc)
        assert "synthetic auth denied" not in str(exc)
        assert ENV["ANGELONE_MPIN"] not in str(exc)
        assert ENV["ANGELONE_TOTP_SECRET"] not in str(exc)
    assert len(fake.calls) == 1


def test_07_success_response_without_jwt_is_unavailable():
    fake = FakeLoginTransport({
        "status": True, "message": "SUCCESS", "errorcode": "",
        "data": {"refreshToken": "synthetic-refresh", "feedToken": "synthetic-feed"},
    })
    provider = make_provider(fake)
    try:
        authenticate(provider, "local-vault")
        raise AssertionError("missing JWT must fail closed")
    except ProviderUnavailable as exc:
        assert "JWT" in str(exc).upper()
    assert len(fake.calls) == 1


def test_08_http_rate_limit_or_forbidden_response_is_not_retried():
    for code in (403, 429):
        class BlockedTransport:
            def __init__(self):
                self.calls = 0

            def __call__(self, method, url, *, headers, json_body=None, timeout=20):
                self.calls += 1
                raise ProviderUnavailable(
                    f"Angel One SmartAPI UNAVAILABLE: HTTP {code}"
                )

        fake = BlockedTransport()
        provider = make_provider(fake)
        try:
            authenticate(provider, "local-vault")
            raise AssertionError(f"HTTP {code} must stop authentication")
        except ProviderUnavailable as exc:
            assert f"HTTP {code}" in str(exc)
        assert fake.calls == 1


def test_09_credential_reference_is_required_and_never_substitutes_for_secret():
    fake = FakeLoginTransport()
    provider = make_provider(fake)
    try:
        authenticate(provider, "")
        raise AssertionError("empty credential reference must fail")
    except ProviderUnavailable:
        pass
    assert fake.calls == []


def test_10_only_login_endpoint_is_called_and_no_order_routes_exist():
    fake = FakeLoginTransport()
    provider = make_provider(fake)
    authenticate(provider, "local-vault")
    assert [call[1] for call in fake.calls] == [LOGIN_URL]
    assert not any(
        any(term in call[1].lower() for term in
            ("/order", "/portfolio", "/holding", "/position", "/fund"))
        for call in fake.calls
    )


def test_11_auth_credentials_and_tokens_are_not_repr_or_exception_content():
    fake = FakeLoginTransport({
        "status": False, "message": "synthetic failure",
        "errorcode": "AB1010", "data": None,
    })
    provider = make_provider(fake)
    assert all(secret not in repr(provider) for secret in ENV.values())
    try:
        authenticate(provider, "local-vault")
    except ProviderUnavailable as exc:
        assert all(secret not in str(exc) for secret in ENV.values())
    else:
        raise AssertionError("synthetic login failure should raise")


def test_12_login_request_does_not_send_a_preexisting_bearer_token():
    fake = FakeLoginTransport()
    provider = make_provider(fake)
    authenticate(provider, "local-vault")
    headers = fake.calls[0][2]
    assert "Authorization" not in headers
    assert headers["X-ClientLocalIP"] == ENV["ANGELONE_CLIENT_LOCAL_IP"]
    assert headers["X-ClientPublicIP"] == ENV["ANGELONE_CLIENT_PUBLIC_IP"]
    assert headers["X-MACAddress"] == ENV["ANGELONE_MAC_ADDRESS"]


def test_13_disconnect_discards_the_minted_jwt():
    fake = FakeLoginTransport()
    provider = make_provider(fake)
    authenticate(provider, "local-vault")
    assert provider._jwt_token == "synthetic-jwt-token"
    provider.disconnect()
    assert provider._jwt_token is None
    try:
        provider._headers()
        raise AssertionError("market-data headers must require authentication")
    except ProviderUnavailable as exc:
        assert "authenticate" in str(exc).lower()


def test_14_invalid_totp_seed_fails_without_sending_login_request():
    fake = FakeLoginTransport()
    env = dict(ENV, ANGELONE_TOTP_SECRET="not-valid-base32!")
    provider = make_provider(fake, env=env)
    try:
        authenticate(transport=fake, env=env)
        raise AssertionError("invalid TOTP seed must fail closed")
    except ProviderUnavailable as exc:
        assert "TOTP" in str(exc)
    assert fake.calls == []


def test_15_failed_reauthentication_discards_any_previous_jwt():
    fake = FakeLoginTransport({
        "status": False, "message": "synthetic failure",
        "errorcode": "AB1010", "data": None,
    })
    env = dict(ENV, ANGELONE_JWT_TOKEN="old-synthetic-jwt")
    provider = make_provider(fake, env=env)
    assert provider._jwt_token == "old-synthetic-jwt"
    try:
        authenticate(provider, "local-vault", env=env)
        raise AssertionError("failed reauthentication must fail")
    except ProviderUnavailable:
        pass
    assert provider._jwt_token is None


def test_16_totp_matches_rfc6238_sha1_reference_vector():
    # RFC 6238 Appendix B: 20-byte ASCII seed, Unix time 59, six digits.
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    instant = dt.datetime.fromtimestamp(59, tz=dt.timezone.utc)
    from stock_intel.angel_provider import AngelProvider
    assert AngelProvider._generate_totp(secret, instant) == "287082"





def test_17_legacy_jwt_authenticate_is_noop_without_login_secrets():
    fake = FakeLoginTransport()
    env = {
        key: value for key, value in ENV.items()
        if key not in ("ANGELONE_CLIENT_CODE", "ANGELONE_MPIN", "ANGELONE_TOTP_SECRET")
    }
    env["ANGELONE_JWT_TOKEN"] = "legacy-synthetic-jwt"
    provider = make_provider(fake, env=env)
    authenticate(provider, "legacy-reference", env=env)
    assert provider._headers()["Authorization"] == "Bearer legacy-synthetic-jwt"
    assert fake.calls == []


def test_18_rejected_login_latches_provider_without_second_network_attempt():
    fake = FakeLoginTransport({
        "status": False, "message": "synthetic rejection",
        "errorcode": "AB1010", "data": None,
    })
    provider = make_provider(fake)
    for _ in range(2):
        try:
            authenticate(provider, "local-vault")
            raise AssertionError("latched failed login must remain unavailable")
        except ProviderUnavailable:
            pass
    assert len(fake.calls) == 1


def test_19_mpin_and_totp_seed_are_not_retained_on_provider_instance():
    fake = FakeLoginTransport()
    provider = make_provider(fake)
    retained = repr(vars(provider))
    assert ENV["ANGELONE_MPIN"] not in retained
    assert ENV["ANGELONE_TOTP_SECRET"] not in retained
    assert not hasattr(provider, "_mpin")
    assert not hasattr(provider, "_totp_secret")


def test_20_default_transport_refuses_redirects():
    import urllib.error
    from unittest.mock import Mock, patch
    from urllib.request import HTTPRedirectHandler
    from stock_intel.angel_provider import _default_transport

    opener = Mock()
    opener.open.side_effect = urllib.error.HTTPError(
        LOGIN_URL, 302, "redirect", {}, None
    )
    with patch("urllib.request.build_opener", return_value=opener) as build:
        try:
            _default_transport(
                "POST", LOGIN_URL,
                headers={"Authorization": "Bearer synthetic-secret",
                         "X-PrivateKey": "synthetic-key"},
                json_body={"synthetic": True},
            )
            raise AssertionError("redirect response must fail closed")
        except ProviderUnavailable:
            pass
    handlers = build.call_args.args
    assert any(
        isinstance(handler, HTTPRedirectHandler)
        and type(handler).redirect_request is not HTTPRedirectHandler.redirect_request
        for handler in handlers
    )

if __name__ == "__main__":
    tests = [(name, fn) for name, fn in sorted(globals().items())
             if name.startswith("test_") and callable(fn)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
        except Exception as exc:
            failed += 1
            print(f"FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"{len(tests) - failed}/{len(tests)} PASS")
    raise SystemExit(1 if failed else 0)
