"""PRISM FinCRM FastAPI backend.

Thin HTTP adapter over the domain layer. Handles auth and HTTP
concerns only; business logic lives in domain/.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel

from domain.entities import DataPayload
from domain.repositories import (
    DataRepository,
    QuarantineRepository,
    default_data,
)
from domain.services import restore_quarantine_item

APP_ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = APP_ROOT / "data" / "fincrm_data.json"
QUARANTINE_PATH = APP_ROOT / "data" / "fincrm_quarantine.json"

app = FastAPI(title="PRISM FinCRM API", version="0.2.0")


def _data_repo() -> DataRepository:
    return DataRepository(DATA_PATH)


def _quarantine_repo() -> QuarantineRepository:
    return QuarantineRepository(QUARANTINE_PATH)


# --- Auth ---


def _get_role_from_token(x_prism_token: str | None) -> str:
    read_token = os.getenv("PRISM_READ_TOKEN")
    admin_token = os.getenv("PRISM_ADMIN_TOKEN")

    if not read_token and not admin_token:
        return "admin"

    if admin_token and x_prism_token and x_prism_token == admin_token:
        return "admin"
    if read_token and x_prism_token and x_prism_token == read_token:
        return "read"
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")


def require_role(min_role: str, x_prism_token: str | None = Header(default=None)) -> str:
    role = _get_role_from_token(x_prism_token)
    if min_role == "read" and role in {"read", "admin"}:
        return role
    if min_role == "admin" and role == "admin":
        return role
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")


def get_read_role(x_prism_token: str | None = Header(default=None)) -> str:
    return require_role("read", x_prism_token=x_prism_token)


def get_admin_role(x_prism_token: str | None = Header(default=None)) -> str:
    return require_role("admin", x_prism_token=x_prism_token)


# --- Endpoints ---


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/data")
def get_data(role: str = Depends(get_read_role)) -> dict[str, list[dict[str, Any]]]:
    return _data_repo().read()


@app.put("/data")
def update_data(
    payload: DataPayload,
    role: str = Depends(get_admin_role),
) -> dict[str, str]:
    _data_repo().write(payload.model_dump())
    return {"status": "saved"}


@app.get("/quarantine")
def get_quarantine(role: str = Depends(get_read_role)) -> list[dict[str, Any]]:
    return _quarantine_repo().read()


class _QuarantineAppendPayload(BaseModel):
    items: list[Any]


@app.post("/quarantine/items")
def quarantine_append(
    payload: _QuarantineAppendPayload,
    role: str = Depends(get_admin_role),
) -> dict[str, str]:
    repo = _quarantine_repo()
    quarantine = repo.read()
    appended_count = 0
    for item in payload.items:
        if isinstance(item, dict):
            quarantine.append(item)
            appended_count += 1
    repo.write(quarantine)
    return {"status": "saved", "count": str(appended_count)}


@app.delete("/quarantine/{item_id}")
def quarantine_delete(
    item_id: str,
    role: str = Depends(get_admin_role),
) -> dict[str, Any]:
    repo = _quarantine_repo()
    quarantine = repo.read()
    new_quarantine = [q for q in quarantine if str(q.get("id")) != item_id]
    repo.write(new_quarantine)
    return {"status": "deleted"}


@app.post("/quarantine/{item_id}/restore")
def quarantine_restore(
    item_id: str,
    role: str = Depends(get_admin_role),
) -> dict[str, Any]:
    try:
        return restore_quarantine_item(item_id, _data_repo(), _quarantine_repo())
    except KeyError:
        raise HTTPException(status_code=404, detail="Quarantine item not found")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# --- Backward-compat helpers for existing tests ---
# Tests monkeypatch main.DATA_PATH / main.QUARANTINE_PATH, so these
# functions create fresh repo instances that read the current module-level paths.


def read_data() -> dict[str, list[dict[str, Any]]]:
    return _data_repo().read()


def write_data(data: dict[str, list[dict[str, Any]]]) -> None:
    _data_repo().write(data)


def read_quarantine() -> list[dict[str, Any]]:
    return _quarantine_repo().read()


def write_quarantine(quarantine_items: list[dict[str, Any]]) -> None:
    _quarantine_repo().write(quarantine_items)
