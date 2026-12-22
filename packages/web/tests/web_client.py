"""Shared by the web tests: an app on a temporary workspace and a client that behaves like the page."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from taxfill_web.app import create_app

PORT = 45678
HOST = f"127.0.0.1:{PORT}"
ORIGIN = f"http://{HOST}"
TOKEN = "launch-token-for-tests"
WRITE = {"Origin": ORIGIN, "X-TaxFill": "1"}


def client_for(root: Path, *, signed_in: bool = True, **kwargs) -> TestClient:
    client = TestClient(create_app(root, TOKEN, port=PORT, **kwargs), base_url=ORIGIN)
    if signed_in:
        opened = client.post("/api/session", json={"token": TOKEN}, headers=WRITE)
        assert opened.status_code == 200
        client.headers["X-TaxFill-Key"] = opened.json()["key"]
    return client


def code(response) -> str:
    body = response.json()
    assert set(body) == {"error"} and set(body["error"]) == {"code", "params"}, body
    return body["error"]["code"]
