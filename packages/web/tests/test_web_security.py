"""The layer in front of every route: Host, Origin, header, cookie, token, body cap, response headers, errors."""
from __future__ import annotations

import asyncio
import importlib.metadata
from concurrent.futures import ThreadPoolExecutor

import pytest
from web_client import HOST, ORIGIN, PORT, TOKEN, WRITE, client_for, code

from taxfill_web.app import create_app
from taxfill_web.security import CSP, MAX_BODY, Session

HEADERS = {
    "content-security-policy": CSP, "cache-control": "no-store", "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer", "x-frame-options": "DENY",
}


@pytest.fixture
def static(tmp_path):
    folder = tmp_path / "static"
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text("<!DOCTYPE html><title>page</title>", encoding="utf-8")
    (folder / "assets" / "app.js").write_text("1", encoding="utf-8")
    (folder / ".hidden").write_text("hidden-file", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside-file", encoding="utf-8")
    (folder / "link.txt").symlink_to(tmp_path / "secret.txt")
    return folder


@pytest.fixture
def client(tmp_path, static):
    return client_for(tmp_path / "ws", static_dir=static)


def test_csp_is_the_agreed_one():
    assert CSP == ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; "
                   "font-src 'self'; connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")


@pytest.mark.parametrize("host", ["evil.example", f"localhost:{PORT}", "127.0.0.1", "127.0.0.1:1", f"{HOST}.evil.example",
                                  f"[::1]:{PORT}", ""])
@pytest.mark.parametrize("path", ["/", "/assets/app.js", "/api/app", "/api/session", "/nothing.txt"])
def test_forged_host_is_refused_everywhere(client, host, path):
    response = client.get(path, headers={"Host": host})
    assert response.status_code == 403 and code(response) == "host_forbidden"


def _asgi(app, headers, *, path="/", method="GET", kind="http", body=()):
    """One raw ASGI call, for requests an HTTP client library will not send."""
    chunks = list(body) or [b""]
    incoming = [{"type": "http.request", "body": c, "more_body": i < len(chunks) - 1} for i, c in enumerate(chunks)]
    if kind == "websocket":
        incoming = [{"type": "websocket.connect"}]
    sent = []

    async def receive():
        return incoming.pop(0)

    async def send(message):
        sent.append(message)

    scope = {"type": kind, "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "path": path,
             "raw_path": path.encode(), "query_string": b"", "root_path": "", "scheme": "http",
             "headers": [(k.encode(), v.encode()) for k, v in headers], "client": ("127.0.0.1", 1),
             "server": ("127.0.0.1", PORT)}
    asyncio.run(app(scope, receive, send))
    return sent, incoming


def test_missing_and_doubled_host_are_refused(tmp_path):
    app = create_app(tmp_path, TOKEN, port=PORT)
    for headers in ([], [("host", HOST), ("host", "evil.example")], [("host", HOST), ("host", HOST)]):
        assert _asgi(app, headers)[0][0]["status"] == 403


WRITES = [("POST", "/api/session", {"token": TOKEN}), ("POST", "/api/returns", {"year": 2025, "kind": "new"}),
          ("PUT", "/api/settings", {"language": "zh"}), ("DELETE", "/api/returns/r_0", None), ("POST", "/", None),
          ("OPTIONS", "/api/returns", None), ("HEAD", "/", None)]


@pytest.mark.parametrize("method, path, body", WRITES)
@pytest.mark.parametrize("headers, expected", [
    ({"X-TaxFill": "1"}, "origin_forbidden"),
    ({"X-TaxFill": "1", "Origin": "null"}, "origin_forbidden"),
    ({"X-TaxFill": "1", "Origin": "http://evil.example"}, "origin_forbidden"),
    ({"X-TaxFill": "1", "Origin": f"https://{HOST}"}, "origin_forbidden"),
    ({"X-TaxFill": "1", "Origin": "http://127.0.0.1:9"}, "origin_forbidden"),
    ({"Origin": ORIGIN}, "header_required"),
    ({"Origin": ORIGIN, "X-TaxFill": "0"}, "header_required"),
])
def test_every_write_needs_origin_and_header(client, method, path, body, headers, expected):
    response = client.request(method, path, json=body, headers=headers)
    assert response.status_code == 403
    if method != "HEAD":
        assert code(response) == expected
    assert client.get("/api/returns").json() == []


def test_a_read_that_names_another_origin_is_refused(client):
    assert code(client.get("/api/returns", headers={"Origin": "http://127.0.0.1:9"})) == "origin_forbidden"
    assert client.get("/api/returns", headers={"Origin": ORIGIN}).status_code == 200


def test_no_cors(client):
    response = client.get("/api/app", headers={"Origin": ORIGIN})
    assert not [h for h in response.headers if h.startswith("access-control")]


@pytest.mark.parametrize("cookie", [None, f"taxfill_session_{PORT}=wrong", f"taxfill_session_{PORT}=",
                                    f"taxfill_session_{PORT}={TOKEN}", "taxfill_session_1=x", f"{TOKEN}", "\u00e9=1"])
def test_api_needs_the_cookie(tmp_path, cookie):
    client = client_for(tmp_path, signed_in=False)
    headers = {} if cookie is None else {"Cookie": cookie.encode("utf-8")}
    for path in ("/api", "/api/app", "/api/returns", "/api/settings", "/api/practice", "/api/unknown"):
        response = client.get(path, headers=headers)
        assert response.status_code == 401 and code(response) == "session_required"
    assert client.post("/api/returns", json={"year": 2025, "kind": "new"}, headers={**WRITE, **headers}).status_code == 401
    assert not (tmp_path / "2025").exists()


@pytest.mark.parametrize("key", [None, "", "wrong", "1", TOKEN, "\u00e9"])
def test_the_cookie_alone_opens_nothing(client, tmp_path, key):
    """A browser sends the cookie to every server on 127.0.0.1, so one that collected it must not get in with it."""
    good = client.headers.pop("X-TaxFill-Key")
    headers = {} if key is None else {"X-TaxFill-Key": key.encode("utf-8")}
    for path in ("/api/app", "/api/returns", "/api/settings", "/api/practice"):
        assert code(client.get(path, headers=headers)) == "session_required"
    made = client.post("/api/returns", json={"year": 2025, "kind": "new"}, headers={**WRITE, **headers})
    assert made.status_code == 401 and not (tmp_path / "ws").exists()
    assert client.get("/api/app", headers={"X-TaxFill-Key": good}).status_code == 200
    client.cookies.clear()
    assert client.get("/api/app", headers={"X-TaxFill-Key": good}).status_code == 401  # nor the key alone


def test_a_wrong_cookie_is_refused_after_sign_in(client):
    name = f"taxfill_session_{PORT}"
    good = client.cookies[name]
    client.cookies.clear()
    assert client.get("/api/app", headers={"Cookie": f"{name}={good[:-1]}"}).status_code == 401
    assert client.get("/api/app", headers={"Cookie": f"other=1; {name}={good}"}).status_code == 200


def test_token_works_once_and_the_cookie_is_locked_down(tmp_path):
    client = client_for(tmp_path, signed_in=False)
    for wrong in ("", "x", TOKEN + "x", "\u4e2d"):
        assert code(client.post("/api/session", json={"token": wrong}, headers=WRITE)) == "token_invalid"
    assert code(client.post("/api/session", content=b'{"token": "\\ud800"}',
                            headers={**WRITE, "Content-Type": "application/json"})) == "token_invalid"
    first = client.post("/api/session", json={"token": TOKEN}, headers=WRITE)
    assert first.status_code == 200 and set(first.json()) == {"key"} and len(first.json()["key"]) >= 43
    name_value, *attributes = first.headers["set-cookie"].split("; ")
    assert name_value.startswith(f"taxfill_session_{PORT}=") and TOKEN not in name_value
    assert first.json()["key"] not in first.headers["set-cookie"] and TOKEN not in first.text
    assert {a.lower() for a in attributes} == {"httponly", "samesite=strict", "path=/"}
    again = client.post("/api/session", json={"token": TOKEN}, headers=WRITE)
    assert again.status_code == 401 and code(again) == "token_invalid" and "set-cookie" not in again.headers
    client.headers["X-TaxFill-Key"] = first.json()["key"]
    assert client.get("/api/app").status_code == 200  # the first session goes on


def test_a_token_raced_for_is_won_once():
    session = Session(TOKEN, PORT)
    with ThreadPoolExecutor(16) as pool:
        won = [c for c in pool.map(lambda _: session.exchange(TOKEN), range(64)) if c]
    assert len(won) == 1
    with pytest.raises(ValueError):
        Session("", PORT)


@pytest.mark.parametrize("path", [
    "/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt", "/%2e%2e%2fsecret.txt", "/assets/..%2f..%2fsecret.txt",
    "/assets/%2e%2e/%2e%2e/secret.txt", "/..%5csecret.txt", "/%2e%2e%5csecret.txt", "/.hidden", "/%2ehidden",
    "/link.txt", "//secret.txt", "/%2fetc/passwd", "/%2fetc%2fhosts", "/x%00.txt", "/index.html%00.js",
    "/C:%5csecret.txt", "/%252e%252e%252fsecret.txt", "/../../secret", "/%2e%2e/%2e%2e/etc/passwd",
])
def test_static_paths_cannot_leave_the_folder(tmp_path, static, path):
    from urllib.parse import unquote  # noqa: PLC0415

    # Raw, because an HTTP client folds ".." before sending; the server decodes the path once, as here.
    sent, _ = _asgi(create_app(tmp_path / "ws", TOKEN, port=PORT, static_dir=static), [("host", HOST)], path=unquote(path))
    body = b"".join(m.get("body", b"") for m in sent)
    assert sent[0]["status"] == 404, body
    assert b"outside-file" not in body and b"hidden-file" not in body and b"root:" not in body


@pytest.mark.parametrize("row_id", ["../2025", "..%2f2025", "%2e%2e%2f2025", "2025", "default", "%2e%2e", "r_0", "r_%00",
                                    "2025%2freturns%2fcheckup-1", "..%5c2025", "%252e%252e%252f2025"])
def test_ids_are_never_paths(client, tmp_path, row_id):
    client.post("/api/returns", json={"year": 2025, "kind": "new"}, headers=WRITE)
    client.post("/api/returns", json={"year": 2025, "kind": "checkup"}, headers=WRITE)
    response = client.delete(f"/api/returns/{row_id}", headers=WRITE)
    assert response.status_code in (404, 405)
    assert code(response) in ("not_found", "method_not_allowed")
    assert len(client.get("/api/returns").json()) == 2


def test_errors_repeat_nothing(client, tmp_path):
    marker = "123-45-6789"
    json_type = {**WRITE, "Content-Type": "application/json"}
    responses = [
        client.post("/api/returns", json={"year": marker, "kind": "new"}, headers=WRITE),
        client.post("/api/returns", json={"year": 2025, "kind": marker}, headers=WRITE),
        client.post("/api/returns", json={"year": 2025, "kind": "new", marker: marker}, headers=WRITE),
        client.post("/api/returns", json=[marker], headers=WRITE),
        client.post("/api/returns", content=f'{{"year": {marker}', headers=json_type),
        client.post("/api/returns", content=marker.encode() + b"\xff\xfe", headers=json_type),
        client.post("/api/returns", content=b"[" * 200_000, headers=json_type),
        client.post("/api/returns", content=marker, headers=WRITE),
        client.put("/api/settings", json={"language": marker}, headers=WRITE),
        client.post("/api/session", json={"token": marker}, headers=WRITE),
        client.delete(f"/api/returns/{marker}", headers=WRITE),
        client.get(f"/api/{marker}"),
        client.get(f"/{marker}.txt"),
    ]
    for response in responses:
        assert 400 <= response.status_code < 500, response.text
        assert code(response)
        assert marker not in response.text and str(tmp_path) not in response.text and "Traceback" not in response.text
    assert responses[0].json() == {"error": {"code": "invalid_request", "params": {"fields": ["body.year"]}}}
    assert responses[2].json()["error"]["params"] == {"fields": ["body.*"]}


def test_an_unhandled_exception_is_a_bare_code(tmp_path, capfd):
    client = client_for(tmp_path)

    @client.app.get("/api/boom")
    def boom():
        raise RuntimeError("123-45-6789 in /Users/someone")

    client.app.router.routes.insert(0, client.app.router.routes.pop())  # ahead of the catch-all
    response = client.get("/api/boom")
    assert response.status_code == 500
    assert response.json() == {"error": {"code": "internal", "params": {}}}
    out, err = capfd.readouterr()
    assert "RuntimeError" in err and "123-45-6789" not in out + err and "/Users" not in out + err


def test_a_storage_failure_is_a_bare_code(tmp_path, capfd):
    (tmp_path / "ws").write_text("a file where the folder should be", encoding="utf-8")
    client = client_for(tmp_path / "ws")
    for response in (client.get("/api/returns"), client.put("/api/settings", json={"language": "en"}, headers=WRITE),
                     client.post("/api/returns", json={"year": 2025, "kind": "new"}, headers=WRITE)):
        assert response.status_code == 500 and code(response) == "storage_unavailable"
        assert str(tmp_path) not in response.text
    assert str(tmp_path) not in "".join(capfd.readouterr())


def test_headers_on_every_kind_of_response(client, tmp_path):
    client.app.add_api_route("/boom.txt", lambda: 1 / 0)
    client.app.router.routes.insert(0, client.app.router.routes.pop())
    row = client.post("/api/returns", json={"year": 2025, "kind": "new"}, headers=WRITE)
    responses = {
        "page": client.get("/"), "script": client.get("/assets/app.js"), "json": client.get("/api/app"), "created": row,
        "no content": client.delete(f"/api/returns/{row.json()['id']}", headers=WRITE),
        "not found": client.get("/none.txt"), "api not found": client.get("/api/none"),
        "wrong method": client.put("/api/app", headers=WRITE),
        "invalid": client.post("/api/returns", json={}, headers=WRITE),
        "bad host": client.get("/", headers={"Host": "evil.example"}), "bad origin": client.post("/"),
        "too large": client.post("/api/returns", content=b"x" * (MAX_BODY + 1), headers=WRITE),
        "crash": client.get("/boom.txt"), "upgrade": client.get("/", headers={"Upgrade": "websocket"}),
        "not built": client_for(tmp_path / "b", static_dir=tmp_path / "none").get("/"),
        "signed out": client_for(tmp_path / "c", signed_in=False).get("/api/app"),
    }
    statuses = {name: r.status_code for name, r in responses.items()}
    assert statuses == {
        "page": 200, "script": 200, "json": 200, "created": 201, "no content": 204, "not found": 404,
        "api not found": 404, "wrong method": 405, "invalid": 422, "bad host": 403, "bad origin": 403, "too large": 413,
        "crash": 500, "upgrade": 400, "not built": 503, "signed out": 401,
    }
    for name, response in responses.items():
        assert {h: response.headers.get(h) for h in HEADERS} == HEADERS, name


def test_body_cap_holds_without_a_length(tmp_path):
    app = create_app(tmp_path, TOKEN, port=PORT)
    headers = [("host", HOST), ("origin", ORIGIN), ("x-taxfill", "1")]
    chunk = b"x" * (MAX_BODY // 2 + 1)
    sent, unread = _asgi(app, headers, path="/api/session", method="POST", body=[chunk] * 5)
    assert sent[0]["status"] == 413 and len(unread) == 3  # it stopped reading at the cap
    for length in (str(MAX_BODY + 1), "9" * 5000, "-1", "x"):
        sent, unread = _asgi(app, [*headers, ("content-length", length)], path="/api/session", method="POST")
        assert sent[0]["status"] == 413 and len(unread) == 1


def test_websockets_are_refused(tmp_path):
    app = create_app(tmp_path, TOKEN, port=PORT)
    sent, _ = _asgi(app, [("host", HOST), ("origin", ORIGIN)], kind="websocket", path="/api/app")
    assert [m["type"] for m in sent] == ["websocket.close"]


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"])
def test_no_api_documentation_is_served(client, path):
    response = client.get(path)
    assert "swagger" not in response.text.lower() and "redoc" not in response.text.lower()
    assert "openapi" not in response.text.lower()


def test_the_web_framework_brings_no_telemetry():
    """FastAPI 0.142 and later has tracing built in; see the bound in pyproject.toml."""
    needs = importlib.metadata.requires("fastapi") or []
    assert not [n for n in needs if "opentelemetry" in n and "extra ==" not in n]
