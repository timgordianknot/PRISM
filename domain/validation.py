"""Domain validation for FinCRM row data.

Provides validate_row() which takes a section key and raw dict,
returning either a cleaned dict or a list of human-readable errors.
This is the single source of truth for what constitutes valid data.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from domain.values import (
    Category,
    ContactStatus,
    DealStage,
    Priority,
)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

ALLOWED_CATEGORIES = [e.value for e in Category]
ALLOWED_CONTACT_STATUSES = [e.value for e in ContactStatus]
ALLOWED_DEAL_STAGES = [e.value for e in DealStage]
ALLOWED_TASK_PRIORITIES = [e.value for e in Priority]


def _safe_float(v: Any) -> float | None:
    try:
        if v is None:
            return None
        if isinstance(v, bool):
            return float(int(v))
        s = str(v).strip().replace("$", "").replace(",", "")
        if s == "":
            return None
        return float(s)
    except Exception:
        return None


def _parse_bool(v: Any) -> bool | None:
    if isinstance(v, bool):
        return v
    if v is None:
        return None
    s = str(v).strip().lower()
    if s in {"true", "1", "yes", "y"}:
        return True
    if s in {"false", "0", "no", "n"}:
        return False
    return None


def _parse_iso_date_value(v: Any) -> str | None:
    try:
        if isinstance(v, datetime):
            return v.date().isoformat()
        if isinstance(v, date):
            return v.isoformat()
        if v is None:
            return None
        s = str(v).strip()
        if s == "":
            return None
        return date.fromisoformat(s).isoformat()
    except Exception:
        return None


def _validate_transaction_row(row: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    errors: list[str] = []
    tx_date = _parse_iso_date_value(row.get("date"))
    if not tx_date:
        errors.append("date must be YYYY-MM-DD")

    merchant = str(row.get("merchant", "")).strip()
    if not merchant:
        errors.append("merchant is required")

    category = str(row.get("category", "")).strip()
    if category not in ALLOWED_CATEGORIES:
        errors.append(f"category must be one of {ALLOWED_CATEGORIES}")

    amount = _safe_float(row.get("amount"))
    if amount is None:
        errors.append("amount must be a number")

    if errors:
        return None, errors
    return {
        "date": tx_date,
        "merchant": merchant,
        "category": category,
        "amount": float(amount),  # type: ignore[arg-type]
    }, []


def _validate_contact_row(row: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    errors: list[str] = []
    name = str(row.get("name", "")).strip()
    if not name:
        errors.append("name is required")

    company = str(row.get("company", "")).strip()
    if not company:
        errors.append("company is required")

    email = str(row.get("email", "")).strip().lower()
    if not email or not EMAIL_RE.match(email):
        errors.append("email must look like an email address")

    status = str(row.get("status", "")).strip()
    if status not in ALLOWED_CONTACT_STATUSES:
        errors.append(f"status must be one of {ALLOWED_CONTACT_STATUSES}")

    if errors:
        return None, errors
    return {"name": name, "company": company, "email": email, "status": status}, []


def _validate_deal_row(row: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    errors: list[str] = []
    deal = str(row.get("deal", "")).strip()
    if not deal:
        errors.append("deal is required")

    company = str(row.get("company", "")).strip()
    if not company:
        errors.append("company is required")

    stage = str(row.get("stage", "")).strip()
    if stage not in ALLOWED_DEAL_STAGES:
        errors.append(f"stage must be one of {ALLOWED_DEAL_STAGES}")

    value = _safe_float(row.get("value"))
    if value is None:
        errors.append("value must be a number")

    if errors:
        return None, errors
    return {"deal": deal, "company": company, "stage": stage, "value": float(value)}, []  # type: ignore[arg-type]


def _validate_task_row(row: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    errors: list[str] = []
    task = str(row.get("task", "")).strip()
    if not task:
        errors.append("task is required")

    owner = str(row.get("owner", "")).strip()
    if not owner:
        errors.append("owner is required")

    due = _parse_iso_date_value(row.get("due"))
    if not due:
        errors.append("due must be YYYY-MM-DD")

    priority = str(row.get("priority", "")).strip()
    if priority not in ALLOWED_TASK_PRIORITIES:
        errors.append(f"priority must be one of {ALLOWED_TASK_PRIORITIES}")

    done = _parse_bool(row.get("done"))
    if done is None:
        errors.append("done must be boolean-like (true/false)")

    if errors:
        return None, errors
    return {"task": task, "owner": owner, "due": due, "priority": priority, "done": bool(done)}, []


def validate_row(section_key: str, row: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    """Validate a single row for a given section.

    Returns (cleaned_row, []) on success, or (None, [error_messages]) on failure.
    """
    if section_key == "transactions":
        return _validate_transaction_row(row)
    if section_key == "contacts":
        return _validate_contact_row(row)
    if section_key == "deals":
        return _validate_deal_row(row)
    if section_key == "tasks":
        return _validate_task_row(row)
    return None, [f"Unknown section: {section_key}"]


def normalize_data(data: Any) -> dict[str, list[dict[str, Any]]]:
    """Ensure data has the expected four-section shape, dropping non-dict rows."""
    normalized: dict[str, list[dict[str, Any]]] = {
        "transactions": [],
        "contacts": [],
        "deals": [],
        "tasks": [],
    }
    if not isinstance(data, dict):
        return normalized
    for key in normalized.keys():
        if isinstance(data.get(key), list):
            normalized[key] = [r for r in data[key] if isinstance(r, dict)]
    return normalized
