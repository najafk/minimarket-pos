"""Layanan Auto-Backup SQLite terjadwal dengan rotasi file otomatis (v1.5.9)."""

from datetime import datetime
from pathlib import Path
from typing import Optional, Union

from src import database

DbPath = Optional[Union[str, Path]]


def get_backup_directory(config: Optional[dict] = None) -> Path:
    custom = str((config or {}).get("auto_backup_dir") or "").strip()
    if custom:
        return Path(custom)
    return Path(database.DB_PATH).parent / "backups"


def run_auto_backup(
    config: Optional[dict] = None,
    db_path: DbPath = None,
    force: bool = False,
) -> dict:
    """Membuat backup SQLite bertanggal dan otomatis menghapus backup terlama di luar batas retensi."""
    cfg = config or {}
    if not force and not bool(cfg.get("auto_backup_enabled", True)):
        return {"skipped": True, "reason": "auto_backup_disabled"}

    backup_dir = get_backup_directory(cfg)
    backup_dir.mkdir(parents=True, exist_ok=True)
    keep_count = max(1, min(365, int(cfg.get("auto_backup_keep", 14))))

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target_path = backup_dir / f"auto_backup_{stamp}.db"
    # Hindari bentrok nama jika dipanggil 2x dalam detik yang sama
    counter = 1
    while target_path.exists():
        target_path = backup_dir / f"auto_backup_{stamp}_{counter}.db"
        counter += 1

    saved = database.backup_database(target_path, source_path=db_path)

    # Rotasi otomatis: pertahankan N file auto_backup_*.db terbaru
    existing = sorted(
        backup_dir.glob("auto_backup_*.db"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    removed: list[str] = []
    for old_file in existing[keep_count:]:
        try:
            old_file.unlink()
            removed.append(str(old_file))
        except OSError:
            pass

    return {
        "skipped": False,
        "file_path": str(saved),
        "size_kb": round(saved.stat().st_size / 1024.0, 1),
        "kept_count": min(len(existing), keep_count),
        "removed_count": len(removed),
    }
