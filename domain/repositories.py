"""Repository layer for FinCRM JSON persistence.

Provides a single, unified implementation of atomic file I/O,
data normalization, and corrupt-file recovery used by both the
FastAPI backend and the Streamlit dashboard.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from domain.validation import normalize_data

_SECTIONS = ("transactions", "contacts", "deals", "tasks")


def _atomic_write_text(path: Path, content: str) -> None:
    """Write content atomically via temp-file-then-rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temp_file:
            temp_name = temp_file.name
            temp_file.write(content)
        Path(temp_name).replace(path)
    finally:
        if temp_name:
            temp_path = Path(temp_name)
            if temp_path.exists():
                try:
                    temp_path.unlink()
                except OSError:
                    pass


def default_data() -> dict[str, list[dict[str, Any]]]:
    """Seed data used when no data file exists or the file is corrupt."""
    return {
        "transactions": [
            {"date": "2026-03-01", "merchant": "Office Depot", "category": "Operations", "amount": -126.42},
            {"date": "2026-03-03", "merchant": "Client Invoice - ACME", "category": "Revenue", "amount": 3200.00},
        ],
        "contacts": [
            {"name": "Jamie Rivera", "company": "ACME Co", "email": "jamie@acme.example", "status": "Active"}
        ],
        "deals": [
            {"deal": "PRISM Retainer", "company": "ACME Co", "stage": "Won", "value": 12000}
        ],
        "tasks": [
            {"task": "Send proposal update", "owner": "Tim", "due": "2026-03-20", "priority": "High", "done": False}
        ],
    }


class DataRepository:
    """Manages read/write of the main FinCRM data JSON file."""

    def __init__(self, path: Path) -> None:
        self._path = path

    @property
    def path(self) -> Path:
        return self._path

    def _ensure_file(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if not self._path.exists():
            _atomic_write_text(self._path, json.dumps(default_data(), indent=2))

    def read(self) -> dict[str, list[dict[str, Any]]]:
        self._ensure_file()
        try:
            parsed = json.loads(self._path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            fallback = default_data()
            self.write(fallback)
            return fallback

        if not isinstance(parsed, dict):
            fallback = default_data()
            self.write(fallback)
            return fallback

        return normalize_data(parsed)

    def read_with_corrupt_backup(self, backup_suffix: str = ".corrupt.json") -> dict[str, list[dict[str, Any]]]:
        """Read data, backing up corrupt files before healing (dashboard behavior)."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if not self._path.exists():
            from domain.services import get_mock_data

            data = get_mock_data()
            self.write(data)
            return normalize_data(data)

        try:
            with self._path.open("r", encoding="utf-8") as f:
                parsed = json.load(f)
            if not isinstance(parsed, dict):
                raise ValueError("Root must be an object")
            return normalize_data(parsed)
        except Exception:
            try:
                backup_path = self._path.with_name(f"{self._path.stem}{backup_suffix}")
                _atomic_write_text(backup_path, self._path.read_text(encoding="utf-8"))
            except Exception:
                pass
            from domain.services import get_mock_data

            data = get_mock_data()
            self.write(data)
            return normalize_data(data)

    def write(self, data: dict[str, list[dict[str, Any]]]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_text(self._path, json.dumps(data, indent=2))


class QuarantineRepository:
    """Manages read/write of the quarantine JSON file."""

    def __init__(self, path: Path) -> None:
        self._path = path

    @property
    def path(self) -> Path:
        return self._path

    def _ensure_file(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if not self._path.exists():
            _atomic_write_text(self._path, "[]")

    def read(self) -> list[dict[str, Any]]:
        self._ensure_file()
        try:
            parsed = json.loads(self._path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            self.write([])
            return []
        if isinstance(parsed, list):
            return [q for q in parsed if isinstance(q, dict)]
        return []

    def write(self, items: list[dict[str, Any]]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_text(self._path, json.dumps(items, indent=2))
