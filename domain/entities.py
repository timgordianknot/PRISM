"""Domain entity models for FinCRM.

These Pydantic models define the canonical shape of each entity.
They are used for validation at system boundaries (API input, CSV import)
and as the shared contract between the API and the dashboard.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator

from domain.values import Category, ContactStatus, DealStage, Priority


class Transaction(BaseModel):
    date: str
    merchant: str
    category: Category
    amount: float

    @field_validator("date")
    @classmethod
    def date_must_be_iso(cls, v: str) -> str:
        from datetime import date as _date

        _date.fromisoformat(v)
        return v

    @field_validator("merchant")
    @classmethod
    def merchant_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("merchant is required")
        return v.strip()


class Contact(BaseModel):
    name: str
    company: str
    email: str
    status: ContactStatus

    @field_validator("name")
    @classmethod
    def name_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("name is required")
        return v.strip()

    @field_validator("company")
    @classmethod
    def company_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("company is required")
        return v.strip()

    @field_validator("email")
    @classmethod
    def email_valid(cls, v: str) -> str:
        import re

        v = v.strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", v):
            raise ValueError("email must look like an email address")
        return v


class Deal(BaseModel):
    deal: str
    company: str
    stage: DealStage
    value: float

    @field_validator("deal")
    @classmethod
    def deal_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("deal is required")
        return v.strip()

    @field_validator("company")
    @classmethod
    def company_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("company is required")
        return v.strip()


class Task(BaseModel):
    task: str
    owner: str
    due: str
    priority: Priority
    done: bool

    @field_validator("task")
    @classmethod
    def task_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("task is required")
        return v.strip()

    @field_validator("owner")
    @classmethod
    def owner_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("owner is required")
        return v.strip()

    @field_validator("due")
    @classmethod
    def due_must_be_iso(cls, v: str) -> str:
        from datetime import date as _date

        _date.fromisoformat(v)
        return v


class QuarantineItem(BaseModel):
    id: str
    section: str
    row: dict[str, Any]
    reasons: list[str] = Field(default_factory=list)
    imported_at: str = ""


class DataPayload(BaseModel):
    """Top-level data shape used by the API and local persistence."""

    transactions: list[dict[str, Any]]
    contacts: list[dict[str, Any]]
    deals: list[dict[str, Any]]
    tasks: list[dict[str, Any]]
