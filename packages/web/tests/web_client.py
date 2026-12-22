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


class Answers:
    """One return's questionnaire, answered through HTTP the way the page does it: every change names the revision of
    the last read. ``put`` returns the response; ``say`` insists on success."""

    def __init__(self, client: TestClient, year: int = 2025, row_id: str | None = None) -> None:
        self.client = client
        if row_id is None:
            made = client.post("/api/returns", json={"year": year, "kind": "new"}, headers=WRITE)
            assert made.status_code == 201, made.text
            row_id = made.json()["id"]
        self.id, self.url = row_id, f"/api/returns/{row_id}"
        self.read()

    def read(self) -> dict:
        response = self.client.get(f"{self.url}/interview")
        assert response.status_code == 200, response.text
        self.page = response.json()
        return self.page

    def put(self, question: str, value=None, *, state: str = "answered", person: str = "taxpayer", revision=None):
        body = {"question": question, "person": person, "state": state, "revision": revision or self.page["revision"]}
        if state == "answered":
            body["value"] = value
        response = self.client.put(f"{self.url}/answers", json=body, headers=WRITE)
        if response.status_code == 200:
            self.page = response.json()
        return response

    def say(self, question: str, value=None, **kwargs) -> dict:
        response = self.put(question, value, **kwargs)
        assert response.status_code == 200, (question, response.text)
        return self.page

    def question(self, id_: str, person: str = "taxpayer") -> dict | None:
        return next((q for q in self.page["questions"] if (q["id"], q["person"]) == (id_, person)), None)

    @property
    def conclusion(self) -> dict:
        return self.page["conclusion"]
