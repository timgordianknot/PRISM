"""Domain services for FinCRM.

Application-level orchestration logic that coordinates repositories
and validation. Used by both the API and the dashboard.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from domain.repositories import DataRepository, QuarantineRepository


def get_mock_data() -> dict[str, list[dict[str, Any]]]:
    """Extended seed data for the dashboard (richer than the API default)."""
    return {
        "transactions": [
            {"date": "2026-03-01", "merchant": "Office Depot", "category": "Operations", "amount": -126.42},
            {"date": "2026-03-03", "merchant": "Client Invoice - ACME", "category": "Revenue", "amount": 3200.00},
            {"date": "2026-03-06", "merchant": "AWS", "category": "Infrastructure", "amount": -214.17},
            {"date": "2026-03-11", "merchant": "Client Invoice - Timberline", "category": "Revenue", "amount": 1850.00},
            {"date": "2026-03-14", "merchant": "Canva Pro", "category": "Software", "amount": -14.99},
        ],
        "contacts": [
            {"name": "Jamie Rivera", "company": "ACME Co", "email": "jamie@acme.example", "status": "Active"},
            {"name": "Avery Patel", "company": "Northline", "email": "avery@northline.example", "status": "Prospect"},
            {"name": "Casey Morgan", "company": "Timberline", "email": "casey@timberline.example", "status": "Active"},
            {"name": "Jordan Lee", "company": "Pioneer Labs", "email": "jordan@pioneer.example", "status": "Dormant"},
        ],
        "deals": [
            {"deal": "PRISM Retainer", "company": "ACME Co", "stage": "Won", "value": 12000},
            {"deal": "Ops Automation", "company": "Northline", "stage": "Proposal", "value": 6400},
            {"deal": "CRM Cleanup", "company": "Timberline", "stage": "Negotiation", "value": 4800},
            {"deal": "Analytics Pilot", "company": "Pioneer Labs", "stage": "Discovery", "value": 3500},
        ],
        "tasks": [
            {"task": "Send proposal update", "owner": "Tim", "due": "2026-03-20", "priority": "High", "done": False},
            {"task": "Review monthly spend", "owner": "Tim", "due": "2026-03-21", "priority": "Medium", "done": False},
            {"task": "Follow up with Avery", "owner": "Tim", "due": "2026-03-22", "priority": "High", "done": True},
        ],
    }


def add_quarantine_items(
    section_key: str,
    quarantine_items: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    reasons_by_row: list[list[str]],
) -> list[dict[str, Any]]:
    """Create quarantine entries for invalid rows and append them to the list.

    Returns the newly added items (for optional API sync).
    """
    now = datetime.utcnow().isoformat() + "Z"
    added: list[dict[str, Any]] = []
    for row, reasons in zip(rows, reasons_by_row):
        item = {
            "id": str(uuid.uuid4()),
            "section": section_key,
            "row": row,
            "reasons": reasons,
            "imported_at": now,
        }
        quarantine_items.append(item)
        added.append(item)
    return added


def restore_quarantine_item(
    item_id: str,
    data_repo: DataRepository,
    quarantine_repo: QuarantineRepository,
) -> dict[str, Any]:
    """Move a quarantined row back into the main data.

    Returns {"status": "restored"} on success.
    Raises ValueError or KeyError on failure.
    """
    quarantine = quarantine_repo.read()
    found = next((q for q in quarantine if str(q.get("id")) == item_id), None)
    if not found:
        raise KeyError("Quarantine item not found")

    section = found.get("section")
    row = found.get("row")
    if not isinstance(section, str) or not isinstance(row, dict):
        raise ValueError("Malformed quarantine item")

    data = data_repo.read()
    if section not in data or not isinstance(data.get(section), list):
        data[section] = []
    data[section].append(row)

    quarantine = [q for q in quarantine if str(q.get("id")) != item_id]
    data_repo.write(data)
    quarantine_repo.write(quarantine)

    return {"status": "restored"}
