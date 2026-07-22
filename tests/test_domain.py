"""Tests for the domain layer (values, validation, repositories, services)."""

from __future__ import annotations

import json
from pathlib import Path

from domain.values import Category, ContactStatus, DealStage, Priority
from domain.validation import (
    validate_row,
    normalize_data,
    ALLOWED_CATEGORIES,
    ALLOWED_CONTACT_STATUSES,
    ALLOWED_DEAL_STAGES,
    ALLOWED_TASK_PRIORITIES,
)
from domain.repositories import DataRepository, QuarantineRepository, default_data
from domain.services import add_quarantine_items, restore_quarantine_item, get_mock_data


# --- Values ---


def test_category_enum_values():
    assert [e.value for e in Category] == ALLOWED_CATEGORIES


def test_contact_status_enum_values():
    assert [e.value for e in ContactStatus] == ALLOWED_CONTACT_STATUSES


def test_deal_stage_enum_values():
    assert [e.value for e in DealStage] == ALLOWED_DEAL_STAGES


def test_priority_enum_values():
    assert [e.value for e in Priority] == ALLOWED_TASK_PRIORITIES


# --- Validation ---


def test_validate_transaction_valid():
    row = {"date": "2026-01-15", "merchant": "Test", "category": "Revenue", "amount": "100.50"}
    result, errors = validate_row("transactions", row)
    assert errors == []
    assert result == {"date": "2026-01-15", "merchant": "Test", "category": "Revenue", "amount": 100.50}


def test_validate_transaction_invalid_date():
    row = {"date": "not-a-date", "merchant": "Test", "category": "Revenue", "amount": "100"}
    result, errors = validate_row("transactions", row)
    assert result is None
    assert "date must be YYYY-MM-DD" in errors


def test_validate_transaction_invalid_category():
    row = {"date": "2026-01-15", "merchant": "Test", "category": "InvalidCat", "amount": "100"}
    result, errors = validate_row("transactions", row)
    assert result is None
    assert any("category" in e for e in errors)


def test_validate_contact_valid():
    row = {"name": "Jo", "company": "Acme", "email": "jo@acme.co", "status": "Active"}
    result, errors = validate_row("contacts", row)
    assert errors == []
    assert result["email"] == "jo@acme.co"


def test_validate_contact_bad_email():
    row = {"name": "Jo", "company": "Acme", "email": "not-an-email", "status": "Active"}
    result, errors = validate_row("contacts", row)
    assert result is None
    assert any("email" in e for e in errors)


def test_validate_deal_valid():
    row = {"deal": "Big Deal", "company": "Corp", "stage": "Won", "value": "5000"}
    result, errors = validate_row("deals", row)
    assert errors == []
    assert result["value"] == 5000.0


def test_validate_task_valid():
    row = {"task": "Do it", "owner": "Me", "due": "2026-05-01", "priority": "High", "done": "true"}
    result, errors = validate_row("tasks", row)
    assert errors == []
    assert result["done"] is True


def test_validate_task_missing_fields():
    row = {"task": "", "owner": "", "due": "bad", "priority": "X", "done": "maybe"}
    result, errors = validate_row("tasks", row)
    assert result is None
    assert len(errors) == 5


def test_validate_unknown_section():
    _, errors = validate_row("unknown_section", {"a": 1})
    assert "Unknown section" in errors[0]


def test_normalize_data_handles_non_dict():
    assert normalize_data("not a dict") == {"transactions": [], "contacts": [], "deals": [], "tasks": []}


def test_normalize_data_filters_non_dict_rows():
    data = {"transactions": [{"a": 1}, "string", 42], "contacts": [], "deals": [], "tasks": []}
    result = normalize_data(data)
    assert len(result["transactions"]) == 1


# --- Repositories ---


def test_data_repository_read_write(tmp_path: Path):
    repo = DataRepository(tmp_path / "data.json")
    payload = {"transactions": [{"x": 1}], "contacts": [], "deals": [], "tasks": []}
    repo.write(payload)
    result = repo.read()
    assert result["transactions"] == [{"x": 1}]


def test_data_repository_recovers_from_corrupt_json(tmp_path: Path):
    data_file = tmp_path / "data.json"
    data_file.write_text("{corrupt!", encoding="utf-8")
    repo = DataRepository(data_file)
    result = repo.read()
    assert set(result.keys()) == {"transactions", "contacts", "deals", "tasks"}
    assert data_file.exists()


def test_quarantine_repository_read_write(tmp_path: Path):
    repo = QuarantineRepository(tmp_path / "q.json")
    items = [{"id": "1", "section": "tasks", "row": {"task": "x"}}]
    repo.write(items)
    result = repo.read()
    assert result == items


def test_quarantine_repository_handles_corrupt(tmp_path: Path):
    q_file = tmp_path / "q.json"
    q_file.write_text("NOT JSON", encoding="utf-8")
    repo = QuarantineRepository(q_file)
    result = repo.read()
    assert result == []


# --- Services ---


def test_add_quarantine_items():
    items: list = []
    rows = [{"task": "bad"}, {"task": "also bad"}]
    reasons = [["reason1"], ["reason2"]]
    added = add_quarantine_items("tasks", items, rows, reasons)
    assert len(added) == 2
    assert len(items) == 2
    assert items[0]["section"] == "tasks"
    assert items[0]["reasons"] == ["reason1"]
    assert "id" in items[0]
    assert "imported_at" in items[0]


def test_restore_quarantine_item_success(tmp_path: Path):
    data_repo = DataRepository(tmp_path / "data.json")
    q_repo = QuarantineRepository(tmp_path / "q.json")

    data_repo.write({"transactions": [], "contacts": [], "deals": [], "tasks": []})
    q_repo.write([{"id": "q1", "section": "tasks", "row": {"task": "restored"}}])

    result = restore_quarantine_item("q1", data_repo, q_repo)
    assert result["status"] == "restored"

    data = data_repo.read()
    assert any(r.get("task") == "restored" for r in data["tasks"])
    assert q_repo.read() == []


def test_restore_quarantine_item_not_found(tmp_path: Path):
    data_repo = DataRepository(tmp_path / "data.json")
    q_repo = QuarantineRepository(tmp_path / "q.json")
    data_repo.write({"transactions": [], "contacts": [], "deals": [], "tasks": []})
    q_repo.write([])

    try:
        restore_quarantine_item("nonexistent", data_repo, q_repo)
        assert False, "Should have raised KeyError"
    except KeyError:
        pass


def test_get_mock_data_has_all_sections():
    data = get_mock_data()
    assert set(data.keys()) == {"transactions", "contacts", "deals", "tasks"}
    assert len(data["transactions"]) >= 3
    assert len(data["contacts"]) >= 3
