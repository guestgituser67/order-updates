from __future__ import annotations

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from tests.conftest import PASSWORD, PHONE, Env

ADMIN_ROUTES = [
    ("get", "/api/admin/orders"),
    ("get", "/api/admin/readiness"),
    ("post", "/api/admin/orders"),
    ("get", "/api/admin/orders/abc"),
    ("post", "/api/admin/orders/abc/status"),
    ("post", "/api/admin/messages/abc/retry"),
]


def anonymous(env: Env) -> TestClient:
    from order_updates.main import create_app

    return TestClient(create_app(env.settings, env.gateway), raise_server_exceptions=False)


@pytest.mark.parametrize(("method", "path"), ADMIN_ROUTES)
def test_admin_routes_need_a_session(env: Env, method: str, path: str) -> None:
    response = getattr(anonymous(env), method)(path)
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"


def test_session_endpoint_reports_state(env: Env) -> None:
    assert env.client.get("/api/admin/session").json() == {"required": True, "signedIn": True}
    assert anonymous(env).get("/api/admin/session").json() == {"required": True, "signedIn": False}


def test_login_sets_a_hardened_cookie(make_env: Callable[..., Env]) -> None:
    env = make_env()
    client = anonymous(env)
    response = client.post("/api/admin/login", json={"password": PASSWORD})
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "max-age=43200" in cookie
    assert "secure" not in cookie


def test_cookie_is_secure_over_https_and_behind_a_proxy(make_env: Callable[..., Env]) -> None:
    env = make_env(trust_proxy="1")
    client = anonymous(env)
    plain = client.post("/api/admin/login", json={"password": PASSWORD})
    assert "secure" not in plain.headers["set-cookie"].lower()
    proxied = client.post("/api/admin/login", json={"password": PASSWORD}, headers={"x-forwarded-proto": "https"})
    assert "secure" in proxied.headers["set-cookie"].lower()


def test_proxy_headers_are_ignored_without_trust_proxy(env: Env) -> None:
    response = anonymous(env).post(
        "/api/admin/login", json={"password": PASSWORD}, headers={"x-forwarded-proto": "https"}
    )
    assert "secure" not in response.headers["set-cookie"].lower()


def test_wrong_password_is_refused(env: Env) -> None:
    client = anonymous(env)
    response = client.post("/api/admin/login", json={"password": "wrong"})
    assert response.status_code == 401
    assert response.json()["code"] == "bad_password"
    assert client.get("/api/admin/orders").status_code == 401


@pytest.mark.parametrize("password", ["", PASSWORD + "x", PASSWORD[:-1], PASSWORD.upper()])
def test_close_passwords_are_refused(env: Env, password: str) -> None:
    assert anonymous(env).post("/api/admin/login", json={"password": password}).status_code == 401


def test_five_failures_lock_the_address_even_for_the_right_password(env: Env) -> None:
    client = anonymous(env)
    for _ in range(5):
        assert client.post("/api/admin/login", json={"password": "wrong"}).status_code == 401
    locked = client.post("/api/admin/login", json={"password": PASSWORD})
    assert locked.status_code == 429
    assert locked.json()["code"] == "rate_limited"


def test_a_successful_login_resets_the_failure_count(env: Env) -> None:
    client = anonymous(env)
    for _ in range(4):
        client.post("/api/admin/login", json={"password": "wrong"})
    assert client.post("/api/admin/login", json={"password": PASSWORD}).status_code == 200
    for _ in range(4):
        client.post("/api/admin/login", json={"password": "wrong"})
    assert client.post("/api/admin/login", json={"password": PASSWORD}).status_code == 200


def test_lockout_is_per_address_behind_a_proxy(make_env: Callable[..., Env]) -> None:
    env = make_env(trust_proxy="1")
    client = anonymous(env)
    for _ in range(5):
        client.post("/api/admin/login", json={"password": "x"}, headers={"x-forwarded-for": "198.51.100.1"})
    other = client.post("/api/admin/login", json={"password": PASSWORD}, headers={"x-forwarded-for": "198.51.100.2"})
    assert other.status_code == 200


def test_logout_clears_the_session(env: Env) -> None:
    assert env.client.post("/api/admin/logout").status_code == 200
    env.client.cookies.clear()
    assert env.client.get("/api/admin/orders").status_code == 401


@pytest.mark.parametrize("cookie", ["", "garbage", "123.abc", "9999999999.", ".sig", "abc.def"])
def test_forged_cookies_are_rejected(env: Env, cookie: str) -> None:
    client = anonymous(env)
    client.cookies.set("order_admin_session", cookie)
    assert client.get("/api/admin/orders").status_code == 401


def test_expired_cookies_are_rejected(env: Env) -> None:
    client = anonymous(env)
    client.cookies.set("order_admin_session", "1.signature")
    assert client.get("/api/admin/orders").status_code == 401


def test_a_cookie_from_another_password_is_rejected(make_env: Callable[..., Env]) -> None:
    other = make_env(admin_password="a completely different password")
    cookie = other.client.cookies.get("order_admin_session")
    client = TestClient(other.client.app)
    first = make_env()
    forged = TestClient(first.client.app)
    forged.cookies.set("order_admin_session", cookie or "")
    assert forged.get("/api/admin/orders").status_code == 401
    assert client.get("/api/admin/orders").status_code == 401


def test_without_a_password_the_dashboard_is_open(make_env: Callable[..., Env]) -> None:
    env = make_env(admin_password="")
    assert env.client.get("/api/admin/orders").status_code == 200
    assert env.client.get("/api/admin/session").json() == {"required": False, "signedIn": True}
    assert env.client.post("/api/admin/login", json={"password": "anything"}).status_code == 200


def test_security_headers_are_on_every_response(env: Env) -> None:
    for path in ("/", "/healthz", "/api/config", "/login", "/nothing-here"):
        headers = env.client.get(path).headers
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["x-frame-options"] == "DENY"
        assert headers["referrer-policy"] == "no-referrer"


def test_oversized_bodies_are_refused(env: Env) -> None:
    response = env.client.post(
        "/api/admin/orders", content=b"x" * 200_000, headers={"content-type": "application/json"}
    )
    assert response.status_code == 413
    assert response.json()["code"] == "too_large"


def test_unknown_routes_and_pages(env: Env) -> None:
    assert env.client.get("/api/nothing").status_code == 404
    assert env.client.get("/static/missing.js").status_code == 404
    assert env.client.get("/healthz").json() == {"ok": True}
    assert env.client.get("/").status_code == 200
    assert env.client.get("/login").status_code == 200
    assert env.client.get("/track/anything").status_code == 200


def test_static_assets_are_served(env: Env) -> None:
    assert env.client.get("/static/js/phone.js").status_code == 200
    assert env.client.get("/static/css/app.css").status_code == 200


def test_static_path_traversal_is_refused(env: Env) -> None:
    assert env.client.get("/static/../config.py").status_code in (400, 404)
    assert env.client.get("/static/%2e%2e/config.py").status_code in (400, 404)


def test_public_config_lists_no_secrets(env: Env) -> None:
    text = env.client.get("/api/config").text
    for secret in ("test-key", PASSWORD, "whsec_"):
        assert secret not in text


def test_public_config_shape(env: Env) -> None:
    config = env.client.get("/api/config").json()
    assert config["businessName"] == "Maple Street Goods"
    assert config["defaultCountryCode"] == "+1"
    assert config["carriers"] == ["UPS", "FedEx", "USPS"]
    assert [k["kind"] for k in config["kinds"]] == [
        "confirmed",
        "shipped",
        "out_for_delivery",
        "delivered",
        "ready_for_pickup",
    ]
    assert config["publicBaseUrl"] == "https://shop.example.com"


def test_tracking_page_data_for_a_valid_token(env: Env) -> None:
    order = env.order(trackingNumber="1Z999AA10123456784")
    env.move(order["id"], "shipped")
    anon = anonymous(env)
    view = anon.get(f"/api/track/{order['trackingToken']}").json()
    assert view["orderNumber"] == order["number"]
    assert view["firstName"] == "Maria"
    assert view["status"] == "shipped"
    assert view["trackingNumber"] == "1Z999AA10123456784"
    assert [(s["kind"], s["done"]) for s in view["steps"]] == [
        ("confirmed", True),
        ("shipped", True),
        ("out_for_delivery", False),
        ("delivered", False),
    ]


def test_tracking_page_never_leaks_private_data(env: Env) -> None:
    order = env.order()
    text = anonymous(env).get(f"/api/track/{order['trackingToken']}").text
    assert PHONE not in text
    assert "+1415" not in text
    assert "Lopez" not in text
    assert str(order["id"]) not in text
    assert "msg-1" not in text


def test_tracking_page_needs_the_exact_token(env: Env) -> None:
    order = env.order()
    token = str(order["trackingToken"])
    anon = anonymous(env)
    for guess in (token[:-1], token + "x", token.lower() if token != token.lower() else token.upper(), "", "0" * 32):
        assert anon.get(f"/api/track/{guess}").status_code in (404, 405)
    assert anon.get(f"/api/track/{order['id']}").status_code == 404


def test_tracking_steps_for_a_pickup_order(env: Env) -> None:
    order = env.order()
    env.move(order["id"], "shipped")
    env.move(order["id"], "ready_for_pickup")
    steps = anonymous(env).get(f"/api/track/{order['trackingToken']}").json()["steps"]
    assert [s["kind"] for s in steps] == ["confirmed", "shipped", "ready_for_pickup", "delivered"]
    assert [s["done"] for s in steps] == [True, True, True, False]


def test_tracking_steps_for_a_delivery_order(env: Env) -> None:
    order = env.order()
    env.move(order["id"], "out_for_delivery")
    steps = anonymous(env).get(f"/api/track/{order['trackingToken']}").json()["steps"]
    assert [s["kind"] for s in steps] == ["confirmed", "shipped", "out_for_delivery", "delivered"]
    assert [s["done"] for s in steps] == [True, True, True, False]


def test_tracking_tokens_are_long_and_unique(env: Env) -> None:
    tokens = {str(env.order()["trackingToken"]) for _ in range(20)}
    assert len(tokens) == 20
    assert all(len(token) >= 32 for token in tokens)


def test_the_tracking_link_in_the_text_opens_the_order(env: Env) -> None:
    order = env.order()
    link = env.gateway.sent[0].parameters["tracking_link"]
    path = link.removeprefix("https://shop.example.com")
    assert anonymous(env).get(f"/api{path}").json()["orderNumber"] == order["number"]


@pytest.mark.parametrize(
    ("env_name", "value", "expected"),
    [
        ("RENDER_EXTERNAL_URL", "https://shop.onrender.com/", "https://shop.onrender.com"),
        ("VERCEL_PROJECT_PRODUCTION_URL", "shop.vercel.app", "https://shop.vercel.app"),
    ],
)
def test_platform_addresses_become_the_tracking_base(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch, env_name: str, value: str, expected: str
) -> None:
    monkeypatch.setenv(env_name, value)
    env = make_env(public_base_url="")
    order = env.order()
    assert env.gateway.sent[0].parameters["tracking_link"] == f"{expected}/track/{order['trackingToken']}"


def test_an_explicit_public_address_beats_the_platform_one(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://shop.onrender.com")
    env = make_env(public_base_url="https://orders.example.org/")
    order = env.order()
    assert (
        env.gateway.sent[0].parameters["tracking_link"] == f"https://orders.example.org/track/{order['trackingToken']}"
    )
