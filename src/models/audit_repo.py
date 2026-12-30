"""Repository Audit Log Keamanan untuk mencatat aksi sensitif kasir & admin (v1.5.9)."""

from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any, Optional, Union

from src import database

DbPath = Optional[Union[str, Path]]


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def log_action(
    aksi: str,
    entitas: str,
    detail: str = "",
    user: Optional[dict] = None,
    entitas_id: Optional[Any] = None,
    db_path: DbPath = None,
) -> Optional[int]:
    """Mencatat aksi sensitif ke tabel ``audit_logs`` secara aman (tidak pernah crash aplikasi)."""
    try:
        user_id = int(user["id"]) if user and user.get("id") is not None else None
        username = (
            str(user.get("username") or user.get("nama") or "")
            if user
            else "system"
        )
        with closing(database.get_connection(db_path)) as conn:
            with conn:
                cur = conn.execute(
                    """
                    INSERT INTO audit_logs (
                        user_id, username, aksi, entitas, entitas_id, detail, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        user_id,
                        username or None,
                        str(aksi).strip().upper(),
                        str(entitas).strip(),
                        str(entitas_id) if entitas_id is not None else None,
                        str(detail).strip() or None,
                        _now_str(),
                    ),
                )
                return int(cur.lastrowid)
    except Exception:
        return None


def list_audit_logs(
    aksi_filter: Optional[str] = None,
    limit: int = 200,
    db_path: DbPath = None,
) -> list[dict]:
    """Mengambil catatan audit log terbaru dengan filter opsional tipe aksi."""
    params: list[Any] = []
    where_sql = ""
    if aksi_filter:
        where_sql = " WHERE aksi = ?"
        params.append(aksi_filter.strip().upper())
    params.append(max(1, min(1000, int(limit))))

    with closing(database.get_connection(db_path)) as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM audit_logs
            {where_sql}
            ORDER BY created_at DESC, id DESC
            LIMIT ?;
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]
