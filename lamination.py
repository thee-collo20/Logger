"""Persistence helpers for lamination orders linked to impregnation shifts."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from db import FACTORY_TIMEZONE, SHIFT_NAMES, get_connection

IMPREGNATION_MACHINES = ("A", "B")
LAMINATION_MACHINES = ("A", "B", "C", "D")


def ensure_lamination_tables() -> None:
    with get_connection() as connection:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS lamination_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                paper_id TEXT NOT NULL,
                shift_date TEXT NOT NULL,
                shift_name TEXT NOT NULL CHECK (shift_name IN ('Day', 'Night')),
                impregnation_machine TEXT CHECK (impregnation_machine IN ('A', 'B')),
                lamination_machine TEXT CHECK (lamination_machine IN ('A', 'B', 'C', 'D')),
                gloss_temperature REAL,
                textured_temperature REAL,
                laminated_boards_output REAL CHECK (laminated_boards_output >= 0),
                order_done INTEGER NOT NULL DEFAULT 0 CHECK (order_done IN (0, 1)),
                created_by TEXT NOT NULL,
                updated_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (paper_id, shift_date, shift_name)
            )"""
        )
        existing = {row["name"] for row in connection.execute("PRAGMA table_info(lamination_orders)")}
        if "laminated_boards_output" not in existing:
            connection.execute("ALTER TABLE lamination_orders ADD COLUMN laminated_boards_output REAL")
        if "order_done" not in existing:
            connection.execute("ALTER TABLE lamination_orders ADD COLUMN order_done INTEGER NOT NULL DEFAULT 0")
        connection.execute(
            """CREATE TABLE IF NOT EXISTS lamination_design_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL REFERENCES lamination_orders(id) ON DELETE CASCADE,
                design TEXT NOT NULL,
                paper_usage REAL NOT NULL CHECK (paper_usage >= 0),
                boards_needed REAL NOT NULL DEFAULT 0 CHECK (boards_needed >= 0),
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            )"""
        )
        usage_columns = {row["name"] for row in connection.execute("PRAGMA table_info(lamination_design_usage)")}
        if "boards_needed" not in usage_columns:
            connection.execute("ALTER TABLE lamination_design_usage ADD COLUMN boards_needed REAL NOT NULL DEFAULT 0")
        connection.execute("PRAGMA foreign_keys = ON")


def list_lamination_orders() -> list[dict[str, Any]]:
    with get_connection() as connection:
        rows = connection.execute(
            """SELECT o.*, COALESCE(SUM(u.paper_usage), 0) AS total_paper_usage,
                      COALESCE(SUM(u.boards_needed), 0) AS total_boards_needed,
                      COUNT(u.id) AS design_count
               FROM lamination_orders o
               LEFT JOIN lamination_design_usage u ON u.order_id = o.id
               GROUP BY o.id ORDER BY o.shift_date DESC, o.shift_name, o.paper_id"""
        ).fetchall()
    return [dict(row) for row in rows]


def lamination_machine_order_counts() -> list[dict[str, Any]]:
    """Return completed and open order totals for every lamination machine."""
    with get_connection() as connection:
        rows = connection.execute(
            """SELECT lamination_machine,
                      SUM(CASE WHEN order_done = 1 THEN 1 ELSE 0 END) AS completed_orders,
                      SUM(CASE WHEN order_done = 0 THEN 1 ELSE 0 END) AS open_orders
               FROM lamination_orders
               WHERE lamination_machine IS NOT NULL
               GROUP BY lamination_machine"""
        ).fetchall()
    counts = {row["lamination_machine"]: dict(row) for row in rows}
    return [
        {
            "machine": machine,
            "completed_orders": int(counts.get(machine, {}).get("completed_orders") or 0),
            "open_orders": int(counts.get(machine, {}).get("open_orders") or 0),
        }
        for machine in LAMINATION_MACHINES
    ]


def save_lamination_order(
    paper_id: str, shift_date: str, shift_name: str, impregnation_machine: str | None,
    lamination_machine: str | None, gloss_temperature: float | None,
    textured_temperature: float | None, actor: str, order_id: int | None = None,
) -> int:
    paper_id = paper_id.strip()
    if not paper_id:
        raise ValueError("Order name is required.")
    if shift_name not in SHIFT_NAMES:
        raise ValueError("Choose a valid shift.")
    if impregnation_machine not in (*IMPREGNATION_MACHINES, None):
        raise ValueError("Choose Machine A or B for impregnation.")
    if lamination_machine not in (*LAMINATION_MACHINES, None):
        raise ValueError("Choose a valid lamination machine.")
    if (gloss_temperature is not None and gloss_temperature < 0) or (textured_temperature is not None and textured_temperature < 0):
        raise ValueError("Temperatures cannot be negative.")
    now = datetime.now(FACTORY_TIMEZONE).isoformat(timespec="seconds")
    with get_connection() as connection:
        if order_id is None:
            cursor = connection.execute(
                """INSERT INTO lamination_orders
                   (paper_id, shift_date, shift_name, impregnation_machine, lamination_machine,
                    gloss_temperature, textured_temperature, created_by, updated_by, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (paper_id, shift_date, shift_name, impregnation_machine, lamination_machine,
                 gloss_temperature, textured_temperature, actor, actor, now, now),
            )
            return int(cursor.lastrowid)
        cursor = connection.execute(
            """UPDATE lamination_orders SET paper_id=?, shift_date=?, shift_name=?,
               impregnation_machine=?, lamination_machine=?, gloss_temperature=?, textured_temperature=?,
               updated_by=?, updated_at=? WHERE id=?""",
            (paper_id, shift_date, shift_name, impregnation_machine, lamination_machine,
             gloss_temperature, textured_temperature, actor, now, int(order_id)),
        )
        if not cursor.rowcount:
            raise ValueError("The selected order no longer exists.")
        return int(order_id)


def assign_lamination_machine(order_id: int, machine: str, actor: str) -> None:
    """Assign or change the lamination machine for an existing order."""
    if machine not in LAMINATION_MACHINES:
        raise ValueError("Choose a valid lamination machine.")
    now = datetime.now(FACTORY_TIMEZONE).isoformat(timespec="seconds")
    with get_connection() as connection:
        cursor = connection.execute(
            "UPDATE lamination_orders SET lamination_machine=?, updated_by=?, updated_at=? WHERE id=?",
            (machine, actor, now, int(order_id)),
        )
        if not cursor.rowcount:
            raise ValueError("The selected order no longer exists.")


def complete_lamination_order(order_id: int, laminated_boards_output: float, actor: str) -> None:
    if laminated_boards_output < 0:
        raise ValueError("Laminated boards output cannot be negative.")
    now = datetime.now(FACTORY_TIMEZONE).isoformat(timespec="seconds")
    with get_connection() as connection:
        cursor = connection.execute(
            """UPDATE lamination_orders
               SET laminated_boards_output=?, order_done=1, updated_by=?, updated_at=?
               WHERE id=?""",
            (float(laminated_boards_output), actor, now, int(order_id)),
        )
        if not cursor.rowcount:
            raise ValueError("The selected order no longer exists.")


def assign_impregnation_machine(order_id: int, machine: str, actor: str) -> None:
    if machine not in IMPREGNATION_MACHINES:
        raise ValueError("Choose Machine A or B.")
    now = datetime.now(FACTORY_TIMEZONE).isoformat(timespec="seconds")
    with get_connection() as connection:
        cursor = connection.execute(
            "UPDATE lamination_orders SET impregnation_machine=?, updated_by=?, updated_at=? WHERE id=?",
            (machine, actor, now, int(order_id)),
        )
        if not cursor.rowcount:
            raise ValueError("The selected order no longer exists.")


def add_design_usage(order_id: int, design: str, paper_usage: float, boards_needed: float, actor: str) -> int:
    clean_design = design.strip()
    if not clean_design:
        raise ValueError("Enter the decorative paper design.")
    if paper_usage < 0:
        raise ValueError("Paper usage cannot be negative.")
    if boards_needed < 0:
        raise ValueError("Amount of boards needed cannot be negative.")
    now = datetime.now(FACTORY_TIMEZONE).isoformat(timespec="seconds")
    with get_connection() as connection:
        cursor = connection.execute(
            """INSERT INTO lamination_design_usage
               (order_id, design, paper_usage, boards_needed, created_by, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (int(order_id), clean_design, float(paper_usage), float(boards_needed), actor, now),
        )
        return int(cursor.lastrowid)


def list_design_usage(order_id: int) -> list[dict[str, Any]]:
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT * FROM lamination_design_usage WHERE order_id=? ORDER BY id", (int(order_id),)
        ).fetchall()
    return [dict(row) for row in rows]


def delete_design_usage(usage_id: int) -> None:
    with get_connection() as connection:
        connection.execute("DELETE FROM lamination_design_usage WHERE id=?", (int(usage_id),))


def delete_lamination_order(order_id: int) -> None:
    with get_connection() as connection:
        connection.execute("DELETE FROM lamination_design_usage WHERE order_id=?", (int(order_id),))
        connection.execute("DELETE FROM lamination_orders WHERE id=?", (int(order_id),))
