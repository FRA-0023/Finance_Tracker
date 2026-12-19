from pathlib import Path
import sqlite3

from db import get_connection, init_db
from src.adapters.outbound.storage.local_backup_storage import LocalBackupStorageAdapter


def test_backup_snapshot_and_atomic_restore_on_existing_db(tmp_path: Path):
    db_path = tmp_path / "source.db"
    backup_dir = tmp_path / "backups"
    init_db(db_path=db_path)

    conn = get_connection(db_path)
    try:
        conn.execute(
            "INSERT INTO transazioni (data, tipologia, importo, conto_id, categoria_id, descrizione) VALUES ('2026-01-15', 'spesa', 42.50, 1, 1, 'Test backup');"
        )
        conn.commit()
    finally:
        conn.close()

    storage = LocalBackupStorageAdapter(db_path, backup_dir)
    snapshot_bytes = storage.create_consistent_snapshot()
    sql_dump = snapshot_bytes.decode("utf-8")

    # Modifica successiva al DB di destinazione prima del restore
    conn = get_connection(db_path)
    try:
        conn.execute("DELETE FROM transazioni;")
        conn.commit()
    finally:
        conn.close()

    storage.restore_snapshot(sql_dump, db_path)

    assert db_path.with_suffix(".bak_pre_restore").exists()
    verify_conn = sqlite3.connect(str(db_path))
    try:
        count = verify_conn.execute("SELECT COUNT(*) FROM transazioni WHERE descrizione = 'Test backup';").fetchone()[0]
        assert count == 1
    finally:
        verify_conn.close()
