"""PRISM FinCRM dashboard.

Coherent implementation order:
1) Local JSON persistence (via domain layer).
2) CSV import/export utilities.
3) Optional FastAPI backend sync (fallback-safe).
"""

from __future__ import annotations

import csv
import json
from io import StringIO
from datetime import date
from pathlib import Path
from typing import Any

import streamlit as st

try:
    import requests
except ImportError:
    requests = None

from domain.validation import (
    validate_row,
    normalize_data,
    ALLOWED_CATEGORIES,
    ALLOWED_CONTACT_STATUSES,
    ALLOWED_DEAL_STAGES,
    ALLOWED_TASK_PRIORITIES,
    _safe_float,
    _parse_bool,
    _parse_iso_date_value,
)
from domain.repositories import DataRepository, QuarantineRepository
from domain.services import add_quarantine_items, get_mock_data

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = PROJECT_ROOT / "data" / "fincrm_data.json"
QUARANTINE_PATH = PROJECT_ROOT / "data" / "fincrm_quarantine.json"
API_BASE_URL = "http://127.0.0.1:8000"

def _data_repo() -> DataRepository:
    return DataRepository(DATA_PATH)


def _quarantine_repo() -> QuarantineRepository:
    return QuarantineRepository(QUARANTINE_PATH)


def api_headers() -> dict[str, str]:
    token = st.session_state.get("api_token") if hasattr(st, "session_state") else None
    if token:
        return {"X-PRISM-TOKEN": str(token)}
    return {}


def load_local_data() -> dict[str, list[dict[str, Any]]]:
    return _data_repo().read_with_corrupt_backup()


def save_local_data(data: dict[str, list[dict[str, Any]]]) -> None:
    _data_repo().write(data)


def load_local_quarantine() -> list[dict[str, Any]]:
    return _quarantine_repo().read()


def save_local_quarantine(quarantine_items: list[dict[str, Any]]) -> None:
    _quarantine_repo().write(quarantine_items)


def to_csv_bytes(rows: list[dict[str, Any]]) -> bytes:
    if not rows:
        return b""
    headers = list(rows[0].keys())
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=headers, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: row.get(k, "") for k in headers})
    return output.getvalue().encode("utf-8")


def parse_csv_text(csv_text: str) -> list[dict[str, str]]:
    if not csv_text.strip():
        return []

    reader = csv.DictReader(StringIO(csv_text))
    if reader.fieldnames is None:
        return []

    normalized_headers = [str(h).strip() if h is not None else "" for h in reader.fieldnames]
    rows: list[dict[str, str]] = []
    for row in reader:
        parsed: dict[str, str] = {}
        for original_header, normalized_header in zip(reader.fieldnames, normalized_headers):
            key = normalized_header or ""
            value = row.get(original_header, "")
            parsed[key] = "" if value is None else str(value).strip()
        rows.append(parsed)
    return rows


def load_data_from_api() -> dict[str, list[dict[str, Any]]] | None:
    if requests is None:
        return None
    try:
        response = requests.get(f"{API_BASE_URL}/data", timeout=3, headers=api_headers())
        response.raise_for_status()
        payload = response.json()
        if isinstance(payload, dict):
            return normalize_data(payload)
    except Exception:
        return None
    return None


def save_data_to_api(data: dict[str, list[dict[str, Any]]]) -> bool:
    if requests is None:
        return False
    try:
        response = requests.put(f"{API_BASE_URL}/data", json=data, timeout=3, headers=api_headers())
        response.raise_for_status()
        return True
    except Exception:
        return False


def load_quarantine_from_api() -> list[dict[str, Any]] | None:
    if requests is None:
        return None
    try:
        response = requests.get(f"{API_BASE_URL}/quarantine", timeout=3, headers=api_headers())
        response.raise_for_status()
        payload = response.json()
        if isinstance(payload, list):
            return [q for q in payload if isinstance(q, dict)]
    except Exception:
        return None
    return None


def append_quarantine_items_to_api(items: list[dict[str, Any]]) -> bool:
    if requests is None or not items:
        return False
    try:
        response = requests.post(
            f"{API_BASE_URL}/quarantine/items",
            json={"items": items},
            timeout=3,
            headers=api_headers(),
        )
        response.raise_for_status()
        return True
    except Exception:
        return False


def delete_quarantine_item_via_api(item_id: str) -> bool:
    if requests is None:
        return False
    try:
        response = requests.delete(f"{API_BASE_URL}/quarantine/{item_id}", timeout=3, headers=api_headers())
        response.raise_for_status()
        return True
    except Exception:
        return False


def persist_data(data: dict[str, list[dict[str, Any]]]) -> None:
    if st.session_state.get("backend_mode"):
        save_data_to_api(data)
    save_local_data(data)


def render_data_tools(section: str, data: dict[str, list[dict[str, Any]]], numeric_keys: list[str] | None = None) -> None:
    numeric_keys = numeric_keys or []
    key = section.lower()
    rows = data[key]

    c1, c2 = st.columns(2)
    with c1:
        st.download_button(
            f"Export {section} CSV",
            data=to_csv_bytes(rows),
            file_name=f"{key}.csv",
            mime="text/csv",
        )
    with c2:
        upload = st.file_uploader(
            f"Import {section} CSV",
            type=["csv"],
            key=f"upload_{key}",
            help="CSV headers should match current column names.",
        )
        if upload is not None:
            try:
                parsed = parse_csv_text(upload.getvalue().decode("utf-8"))
                valid_rows: list[dict[str, Any]] = []
                invalid_rows: list[dict[str, Any]] = []
                invalid_reasons: list[list[str]] = []

                for row in parsed:
                    normalized, reasons = validate_row(key, dict(row))
                    if reasons:
                        invalid_rows.append(dict(row))
                        invalid_reasons.append(reasons)
                    else:
                        assert normalized is not None
                        valid_rows.append(normalized)

                st.session_state.quarantine_items = st.session_state.get("quarantine_items", [])
                if invalid_rows:
                    new_items = add_quarantine_items(key, st.session_state.quarantine_items, invalid_rows, invalid_reasons)
                    save_local_quarantine(st.session_state.quarantine_items)
                    if st.session_state.get("backend_mode"):
                        append_quarantine_items_to_api(new_items)

                data[key] = valid_rows
                persist_data(data)

                if invalid_rows:
                    st.warning(
                        f"Imported {len(valid_rows)} {section.lower()} row(s), quarantined {len(invalid_rows)} invalid row(s)."
                    )
                else:
                    st.success(f"Imported {len(valid_rows)} {section.lower()} row(s).")
            except Exception as exc:
                st.error(f"Import failed: {exc}")


def render_overview(data: dict[str, list[dict[str, Any]]]) -> None:
    transactions = data["transactions"]
    deals = data["deals"]
    contacts = data["contacts"]
    tasks = data["tasks"]

    revenue = 0.0
    for t in transactions:
        amt = _safe_float(t.get("amount"))
        if amt is not None and amt > 0:
            revenue += amt

    expenses = sum(
        (-amt) for t in transactions if (amt := _safe_float(t.get("amount"))) is not None and amt < 0
    )

    pipeline = 0.0
    for d in deals:
        val = _safe_float(d.get("value"))
        if d.get("stage") != "Won" and val is not None:
            pipeline += val

    open_tasks = sum(1 for t in tasks if _parse_bool(t.get("done")) is False or (t.get("done") is None))
    active_contacts = sum(1 for c in contacts if c.get("status") == "Active")

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Revenue", f"${revenue:,.2f}")
    c2.metric("Expenses", f"${expenses:,.2f}")
    c3.metric("Pipeline", f"${pipeline:,.0f}")
    c4.metric("Open Tasks", open_tasks)
    c5.metric("Active Contacts", active_contacts)

    st.subheader("Quick Snapshot")
    st.dataframe(transactions, width="stretch", hide_index=True)


def render_transactions(data: dict[str, list[dict[str, Any]]]) -> None:
    st.subheader("Transactions")
    st.caption("Track cash in and cash out. Current values are mock data.")
    st.dataframe(data["transactions"], width="stretch", hide_index=True)

    with st.expander("Add mock transaction"):
        with st.form("add_tx"):
            tx_date = st.date_input("Date")
            merchant = st.text_input("Merchant")
            category = st.selectbox("Category", ALLOWED_CATEGORIES)
            amount = st.number_input("Amount", value=0.0, step=10.0)
            submit = st.form_submit_button("Add")
            if submit:
                candidate = {
                    "date": tx_date.isoformat(),
                    "merchant": merchant,
                    "category": category,
                    "amount": float(amount),
                }
                normalized, reasons = validate_row("transactions", candidate)
                if reasons:
                    st.error("Could not save transaction: " + "; ".join(reasons))
                else:
                    assert normalized is not None
                    data["transactions"].append(normalized)
                    persist_data(data)
                    st.success("Transaction saved.")
    render_data_tools("Transactions", data, numeric_keys=["amount"])


def render_contacts(data: dict[str, list[dict[str, Any]]]) -> None:
    st.subheader("Contacts")
    st.dataframe(data["contacts"], width="stretch", hide_index=True)

    with st.expander("Add mock contact"):
        with st.form("add_contact"):
            name = st.text_input("Name")
            company = st.text_input("Company")
            email = st.text_input("Email")
            status = st.selectbox("Status", ALLOWED_CONTACT_STATUSES)
            submit = st.form_submit_button("Add")
            if submit:
                candidate = {
                    "name": name,
                    "company": company,
                    "email": email,
                    "status": status,
                }
                normalized, reasons = validate_row("contacts", candidate)
                if reasons:
                    st.error("Could not save contact: " + "; ".join(reasons))
                else:
                    assert normalized is not None
                    data["contacts"].append(normalized)
                    persist_data(data)
                    st.success("Contact saved.")
    render_data_tools("Contacts", data)


def render_deals(data: dict[str, list[dict[str, Any]]]) -> None:
    st.subheader("Deals")
    st.dataframe(data["deals"], width="stretch", hide_index=True)

    stage_filter = st.multiselect(
        "Filter stages",
        ALLOWED_DEAL_STAGES,
        default=["Discovery", "Proposal", "Negotiation", "Won"],
    )
    filtered = [d for d in data["deals"] if d.get("stage") in stage_filter]
    st.write(f"Showing {len(filtered)} deal(s)")
    st.dataframe(filtered, width="stretch", hide_index=True)
    render_data_tools("Deals", data, numeric_keys=["value"])


def render_tasks(data: dict[str, list[dict[str, Any]]]) -> None:
    st.subheader("Tasks")
    edited = st.data_editor(
        data["tasks"],
        width="stretch",
        hide_index=True,
        column_config={
            "done": st.column_config.CheckboxColumn("Done"),
            "priority": st.column_config.SelectboxColumn("Priority", options=ALLOWED_TASK_PRIORITIES),
        },
        key="tasks_editor",
    )
    if edited != data["tasks"]:
        valid_rows: list[dict[str, Any]] = []
        invalid_rows: list[dict[str, Any]] = []
        invalid_reasons: list[list[str]] = []

        for row in edited:
            normalized, reasons = validate_row("tasks", dict(row))
            if reasons:
                invalid_rows.append(dict(row))
                invalid_reasons.append(reasons)
            else:
                assert normalized is not None
                valid_rows.append(normalized)

        data["tasks"] = valid_rows
        persist_data(data)
        if invalid_rows:
            st.session_state.quarantine_items = st.session_state.get("quarantine_items", [])
            new_items = add_quarantine_items("tasks", st.session_state.quarantine_items, invalid_rows, invalid_reasons)
            save_local_quarantine(st.session_state.quarantine_items)
            if st.session_state.get("backend_mode"):
                append_quarantine_items_to_api(new_items)
            st.warning(f"Saved {len(valid_rows)} task(s). Quarantined {len(invalid_rows)} invalid row(s).")
        else:
            st.success("Tasks saved.")
    render_data_tools("Tasks", data)


def render_quarantine_page(mock_data: dict[str, list[dict[str, Any]]]) -> None:
    st.subheader("Quarantine (validation failures)")
    st.caption("Invalid imported/edited rows are stored here so they can be reviewed and restored safely.")

    quarantine_items: list[dict[str, Any]] = st.session_state.get("quarantine_items", [])
    if "quarantine_items" not in st.session_state:
        st.session_state.quarantine_items = quarantine_items

    section_label_map = {
        "transactions": "Transactions",
        "contacts": "Contacts",
        "deals": "Deals",
        "tasks": "Tasks",
    }
    section = st.selectbox("Section", ["transactions", "contacts", "deals", "tasks"], format_func=lambda s: section_label_map[s])
    items = [q for q in quarantine_items if q.get("section") == section]
    items = sorted(items, key=lambda q: q.get("imported_at", ""), reverse=True)

    st.write(f"{len(items)} quarantined item(s)")
    if not items:
        st.info("No quarantined items right now.")
        return

    preview_rows = []
    for it in items[:50]:
        reasons = it.get("reasons") or []
        preview_rows.append(
            {
                "id": it.get("id"),
                "imported_at": it.get("imported_at", ""),
                "reasons": "; ".join(reasons[:2]) + ("..." if len(reasons) > 2 else ""),
            }
        )
    st.dataframe(preview_rows, width="stretch", hide_index=True)

    selected_id = st.selectbox("Pick an item to restore", [it["id"] for it in items])
    selected = next((it for it in items if it["id"] == selected_id), None)
    if not selected:
        st.error("Selected item not found.")
        return

    row = selected.get("row", {}) or {}
    reasons = selected.get("reasons", []) or []
    st.warning("Reason(s): " + "; ".join(reasons))

    def safe_date_input_value(v: Any) -> date:
        parsed = _parse_iso_date_value(v)
        if parsed:
            try:
                return date.fromisoformat(parsed)
            except Exception:
                pass
        return date.today()

    with st.form(f"restore_form_{selected_id}"):
        if section == "transactions":
            tx_dt = st.date_input("date", value=safe_date_input_value(row.get("date")))
            merchant = st.text_input("merchant", value=str(row.get("merchant", "")))
            category = st.selectbox("category", ALLOWED_CATEGORIES, index=max(0, ALLOWED_CATEGORIES.index(row.get("category"))) if row.get("category") in ALLOWED_CATEGORIES else 0)
            amount = st.number_input("amount", value=_safe_float(row.get("amount")) or 0.0, step=10.0)
            submit_label = "Restore transaction"
            submitted = st.form_submit_button(submit_label)
            if submitted:
                candidate = {"date": tx_dt.isoformat(), "merchant": merchant, "category": category, "amount": float(amount)}
                normalized, row_reasons = validate_row("transactions", candidate)
                if row_reasons:
                    st.error("Still invalid: " + "; ".join(row_reasons))
                else:
                    assert normalized is not None
                    mock_data["transactions"].append(normalized)
                    st.session_state.quarantine_items = [it for it in st.session_state.quarantine_items if it.get("id") != selected_id]
                    persist_data(mock_data)
                    if st.session_state.get("backend_mode"):
                        if not delete_quarantine_item_via_api(selected_id):
                            st.warning("Restored locally, but failed to delete quarantine item on the backend (permissions or connectivity).")
                    save_local_quarantine(st.session_state.quarantine_items)
                    st.success("Restored.")
                    st.rerun()

        elif section == "contacts":
            name = st.text_input("name", value=str(row.get("name", "")))
            company = st.text_input("company", value=str(row.get("company", "")))
            email = st.text_input("email", value=str(row.get("email", "")))
            status = st.selectbox(
                "status",
                ALLOWED_CONTACT_STATUSES,
                index=max(0, ALLOWED_CONTACT_STATUSES.index(row.get("status"))) if row.get("status") in ALLOWED_CONTACT_STATUSES else 0,
            )
            submitted = st.form_submit_button("Restore contact")
            if submitted:
                candidate = {"name": name, "company": company, "email": email, "status": status}
                normalized, row_reasons = validate_row("contacts", candidate)
                if row_reasons:
                    st.error("Still invalid: " + "; ".join(row_reasons))
                else:
                    assert normalized is not None
                    mock_data["contacts"].append(normalized)
                    st.session_state.quarantine_items = [it for it in st.session_state.quarantine_items if it.get("id") != selected_id]
                    persist_data(mock_data)
                    if st.session_state.get("backend_mode"):
                        if not delete_quarantine_item_via_api(selected_id):
                            st.warning("Restored locally, but failed to delete quarantine item on the backend (permissions or connectivity).")
                    save_local_quarantine(st.session_state.quarantine_items)
                    st.success("Restored.")
                    st.rerun()

        elif section == "deals":
            deal = st.text_input("deal", value=str(row.get("deal", "")))
            company = st.text_input("company", value=str(row.get("company", "")))
            stage = st.selectbox(
                "stage",
                ALLOWED_DEAL_STAGES,
                index=max(0, ALLOWED_DEAL_STAGES.index(row.get("stage"))) if row.get("stage") in ALLOWED_DEAL_STAGES else 0,
            )
            value = st.number_input("value", value=_safe_float(row.get("value")) or 0.0, step=100.0)
            submitted = st.form_submit_button("Restore deal")
            if submitted:
                candidate = {"deal": deal, "company": company, "stage": stage, "value": float(value)}
                normalized, row_reasons = validate_row("deals", candidate)
                if row_reasons:
                    st.error("Still invalid: " + "; ".join(row_reasons))
                else:
                    assert normalized is not None
                    mock_data["deals"].append(normalized)
                    st.session_state.quarantine_items = [it for it in st.session_state.quarantine_items if it.get("id") != selected_id]
                    persist_data(mock_data)
                    if st.session_state.get("backend_mode"):
                        if not delete_quarantine_item_via_api(selected_id):
                            st.warning("Restored locally, but failed to delete quarantine item on the backend (permissions or connectivity).")
                    save_local_quarantine(st.session_state.quarantine_items)
                    st.success("Restored.")
                    st.rerun()

        elif section == "tasks":
            task = st.text_input("task", value=str(row.get("task", "")))
            owner = st.text_input("owner", value=str(row.get("owner", "")))
            due = st.date_input("due", value=safe_date_input_value(row.get("due")))
            priority = st.selectbox(
                "priority",
                ALLOWED_TASK_PRIORITIES,
                index=max(0, ALLOWED_TASK_PRIORITIES.index(row.get("priority"))) if row.get("priority") in ALLOWED_TASK_PRIORITIES else 0,
            )
            done_default = _parse_bool(row.get("done"))
            done = st.checkbox("done", value=bool(done_default) if done_default is not None else False)
            submitted = st.form_submit_button("Restore task")
            if submitted:
                candidate = {"task": task, "owner": owner, "due": due.isoformat(), "priority": priority, "done": bool(done)}
                normalized, row_reasons = validate_row("tasks", candidate)
                if row_reasons:
                    st.error("Still invalid: " + "; ".join(row_reasons))
                else:
                    assert normalized is not None
                    mock_data["tasks"].append(normalized)
                    st.session_state.quarantine_items = [it for it in st.session_state.quarantine_items if it.get("id") != selected_id]
                    persist_data(mock_data)
                    if st.session_state.get("backend_mode"):
                        if not delete_quarantine_item_via_api(selected_id):
                            st.warning("Restored locally, but failed to delete quarantine item on the backend (permissions or connectivity).")
                    save_local_quarantine(st.session_state.quarantine_items)
                    st.success("Restored.")
                    st.rerun()

    st.divider()
    if st.button("Delete quarantined item permanently", key=f"delete_{selected_id}"):
        if st.session_state.get("backend_mode"):
            if not delete_quarantine_item_via_api(selected_id):
                st.warning("Failed to delete quarantine item on the backend (permissions or connectivity). Local delete will still proceed.")
        st.session_state.quarantine_items = [it for it in st.session_state.quarantine_items if it.get("id") != selected_id]
        save_local_quarantine(st.session_state.quarantine_items)
        st.success("Deleted.")
        st.rerun()


def main() -> None:
    st.set_page_config(page_title="FinCRM Dashboard", layout="wide")
    st.title("FinCRM Dashboard")
    st.write("Usable mock prototype for finance + CRM workflow.")

    if "backend_mode" not in st.session_state:
        st.session_state.backend_mode = False
    if "api_token" not in st.session_state:
        st.session_state.api_token = ""

    with st.sidebar.expander("Storage Mode", expanded=True):
        backend_toggle = st.toggle("Use FastAPI backend", value=st.session_state.backend_mode)
        st.session_state.backend_mode = backend_toggle
        st.session_state.api_token = st.text_input(
            "API token (optional)",
            value=st.session_state.api_token,
            type="password",
            help="Used for backend sync. If admin tokens are configured on the API, this token should be the admin token to restore/delete quarantined items.",
        )
        st.caption("Backend URL: http://127.0.0.1:8000")

    if "quarantine_items" not in st.session_state:
        if st.session_state.backend_mode:
            remote_quarantine = load_quarantine_from_api()
            st.session_state.quarantine_items = remote_quarantine if remote_quarantine else load_local_quarantine()
        else:
            st.session_state.quarantine_items = load_local_quarantine()

    if "mock_data" not in st.session_state:
        if st.session_state.backend_mode:
            remote_data = load_data_from_api()
            st.session_state.mock_data = remote_data if remote_data else load_local_data()
        else:
            st.session_state.mock_data = load_local_data()

    if st.sidebar.button("Reload Data"):
        if st.session_state.backend_mode:
            remote_data = load_data_from_api()
            st.session_state.mock_data = remote_data if remote_data else load_local_data()
            remote_quarantine = load_quarantine_from_api()
            st.session_state.quarantine_items = remote_quarantine if remote_quarantine else load_local_quarantine()
        else:
            st.session_state.mock_data = load_local_data()
            st.session_state.quarantine_items = load_local_quarantine()
        st.rerun()

    if st.sidebar.button("Save All Now"):
        persist_data(st.session_state.mock_data)
        save_local_quarantine(st.session_state.quarantine_items)
        st.sidebar.success("Saved.")

    st.sidebar.header("Navigation")
    page = st.sidebar.radio(
        "Go to",
        ["Overview", "Transactions", "Contacts", "Deals", "Tasks", "Quarantine"],
    )

    if page == "Overview":
        render_overview(st.session_state.mock_data)
    elif page == "Transactions":
        render_transactions(st.session_state.mock_data)
    elif page == "Contacts":
        render_contacts(st.session_state.mock_data)
    elif page == "Deals":
        render_deals(st.session_state.mock_data)
    elif page == "Tasks":
        render_tasks(st.session_state.mock_data)
    elif page == "Quarantine":
        render_quarantine_page(st.session_state.mock_data)


if __name__ == "__main__":
    main()
