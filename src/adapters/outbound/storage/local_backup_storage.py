"""
Adapter di persistenza per backup e disaster recovery su filesystem locale e storage cloud.
Utilizza la Backup API nativa di SQLite per garantire consistenza atomica in WAL mode.
"""

import io
import os
import shutil
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional

from src.core.ports.backup_storage_port import IBackupStoragePort


class LocalBackupStorageAdapter(IBackupStoragePort):
    def __init__(self, db_path: Path, primary_backup_dir: Path):
        self.db_path = db_path
        self.primary_dir = primary_backup_dir
        self.primary_dir.mkdir(parents=True, exist_ok=True)

    def create_consistent_snapshot(self) -> bytes:
        if not self.db_path.exists():
            raise FileNotFoundError(f"Database non trovato in: {self.db_path}")

        source_conn = sqlite3.connect(str(self.db_path))
        mem_conn = sqlite3.connect(":memory:")
        try:
            # La Backup API online evita frame WAL troncati che una copia file grezza produrrebbe durante scritture concorrenti
            source_conn.backup(mem_conn)

            buffer = io.BytesIO()
            for line in mem_conn.iterdump():
                buffer.write(f"{line}\n".encode("utf-8"))

            return buffer.getvalue()
        finally:
            source_conn.close()
            mem_conn.close()

    def save_snapshot(self, payload: bytes, filename: str) -> Path:
        base_dir = self.primary_dir.resolve()
        target_file = (base_dir / filename).resolve()
        if not target_file.is_relative_to(base_dir):
            raise ValueError(f"Nome file di backup non valido (path traversal): {filename}")
        target_file.write_bytes(payload)
        return target_file

    def replicate_snapshot(self, source_file: Path, destination_dir: Path) -> Path:
        destination_dir.mkdir(parents=True, exist_ok=True)
        dest_file = destination_dir / source_file.name
        shutil.copy2(source_file, dest_file)
        return dest_file

    def prune_snapshots(self, directory: Path, keep_last: int = 5, max_age_days: Optional[int] = 14) -> List[Path]:
        if not directory.exists():
            return []

        backup_files = sorted(
            directory.glob("finance_backup_*.enc"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )

        removed: List[Path] = []
        cutoff_time = datetime.now() - timedelta(days=max_age_days) if max_age_days else None

        for idx, f in enumerate(backup_files):
            # Taglia subito qualsiasi copia oltre la quota keep_last
            if idx >= keep_last:
                try:
                    f.unlink()
                    removed.append(f)
                except OSError:
                    pass
                continue

            # La condizione idx > 0 garantisce che lo snapshot piu recente sopravviva sempre anche oltre la finestra temporale
            if cutoff_time and idx > 0:
                file_mtime = datetime.fromtimestamp(f.stat().st_mtime)
                if file_mtime < cutoff_time:
                    try:
                        f.unlink()
                        removed.append(f)
                    except OSError:
                        pass

        return removed

    def restore_snapshot(self, sql_dump: str, target_path: Path) -> None:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        # Costruisce prima il DB in un file di staging per evitare corruzione del target se il dump SQL fallisce a metà
        tmp_path = target_path.with_name(f".{target_path.name}.restore_tmp")
        if tmp_path.exists():
            tmp_path.unlink()

        conn = sqlite3.connect(str(tmp_path))
        try:
            conn.executescript(sql_dump)
        except Exception:
            conn.close()
            if tmp_path.exists():
                tmp_path.unlink()
            raise
        conn.close()

        # Conserva uno snapshot pre-ripristino e sostituisce atomicamente con os.replace
        if target_path.exists():
            safety_copy = target_path.with_suffix(".bak_pre_restore")
            shutil.copy2(target_path, safety_copy)

        os.replace(tmp_path, target_path)
