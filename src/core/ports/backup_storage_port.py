"""
Interfaccia della porta per lo storage di disaster recovery e snapshot del database.
"""

from abc import ABC, abstractmethod
from pathlib import Path
from typing import List, Optional


class IBackupStoragePort(ABC):
    @abstractmethod
    def create_consistent_snapshot(self) -> bytes:
        """Crea uno snapshot atomico e consistente del database in memoria."""
        pass

    @abstractmethod
    def save_snapshot(self, payload: bytes, filename: str) -> Path:
        """Salva lo snapshot cifrato nella directory primaria di backup."""
        pass

    @abstractmethod
    def replicate_snapshot(self, source_file: Path, destination_dir: Path) -> Path:
        """Replica lo snapshot cifrato nella destinazione secondaria di disaster recovery."""
        pass

    @abstractmethod
    def prune_snapshots(self, directory: Path, keep_last: int, max_age_days: Optional[int]) -> List[Path]:
        """Esegue la rotazione e pulizia degli snapshot obsoleti."""
        pass

    @abstractmethod
    def restore_snapshot(self, sql_dump: str, target_path: Path) -> None:
        """Ripristina i dati da uno script SQL decifrato."""
        pass
