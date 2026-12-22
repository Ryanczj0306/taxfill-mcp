"""Settings of the workspace: the language, or null to follow the browser."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict

router = APIRouter()


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    language: Literal["zh", "en"] | None


@router.get("/api/settings")
def get_settings(request: Request) -> dict:
    return request.app.state.settings.load()


@router.put("/api/settings")
def put_settings(body: SettingsIn, request: Request) -> dict:
    return request.app.state.settings.save(body.language)
