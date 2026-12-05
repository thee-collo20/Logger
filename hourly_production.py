"""SQLite persistence for hourly production photos and associated readings."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from db import FACTORY_TIMEZONE, MAX_UPLOAD_BYTES, get_connection, shift_for_datetime

_ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}


def ensure_hourly_production_table() -> None:
    """Create the hourly production capture table if it does not exist."""
    with get_connection() as connection:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS hourly_production_captures (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                image_filename TEXT NOT NULL,
                image_mime_type TEXT NOT NULL,
                image_data BLOB NOT NULL,
                pieces_produced INTEGER NOT NULL CHECK (pieces_produced >= 0),
                average_line_speed REAL NOT NULL CHECK (average_line_speed >= 0),
                captured_at TEXT NOT NULL,
                shift_date TEXT NOT NULL,
                shift_name TEXT NOT NULL CHECK (shift_name IN ('Day', 'Night')),
                captured_by TEXT NOT NULL
            )"""
        )


def save_hourly_production_capture(
    filename: str,
    mime_type: str,
    image_data: bytes,
    pieces_produced: int,
    average_line_speed: float,
    actor: str,
) -> int:
    """Save one production-level hourly oven photo and its associated readings."""
    if mime_type not in _ALLOWED_IMAGE_TYPES:
        raise ValueError("Upload or capture a JPG, PNG, or WebP image.")
    if not image_data or len(image_data) > MAX_UPLOAD_BYTES:
        raise ValueError("The image must be non-empty and no larger than 10 MB.")
    if int(pieces_produced) < 0:
        raise ValueError("Number of pieces cannot be negative.")
    if float(average_line_speed) < 0:
        raise ValueError("Average line speed cannot be negative.")

    now = datetime.now(FACTORY_TIMEZONE)
    shift_date, shift_name = shift_for_datetime(now)
    clean_name = Path(filename).name.strip()[:255] or f"oven-temperatures-{now:%Y%m%d-%H%M%S}.jpg"
    with get_connection() as connection:
        cursor = connection.execute(
            """INSERT INTO hourly_production_captures
               (image_filename, image_mime_type, image_data, pieces_produced,
                average_line_speed, captured_at, shift_date, shift_name, captured_by)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (clean_name, mime_type, sqlite3.Binary(image_data), int(pieces_produced),
             float(average_line_speed), now.isoformat(timespec="seconds"), shift_date, shift_name, actor),
        )
        return int(cursor.lastrowid)


def get_hourly_production_captures(limit: int = 200) -> list[dict[str, Any]]:
    """Return recent hourly production captures, newest first."""
    safe_limit = max(1, min(int(limit), 1000))
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT * FROM hourly_production_captures ORDER BY captured_at DESC, id DESC LIMIT ?",
            (safe_limit,),
        ).fetchall()
    return [dict(row) for row in rows]
