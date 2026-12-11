"""
Interfaccia della porta per il vault crittografico delle credenziali di sistema.
"""

from abc import ABC, abstractmethod
from typing import Optional


class IVaultPort(ABC):
    @abstractmethod
    def get_secret(self, target_name: str) -> Optional[str]:
        """Recupera il segreto memorizzato in modo persistente nel vault di sistema."""
        pass

    @abstractmethod
    def set_secret(self, target_name: str, secret: str) -> bool:
        """Archivia un segreto nel vault di sistema."""
        pass

    @abstractmethod
    def delete_secret(self, target_name: str) -> bool:
        """Rimuove un segreto dal vault."""
        pass

    @abstractmethod
    def verify_secret(self, candidate: str, target_name: str) -> bool:
        """Valida un candidato segreto con confronto a tempo costante."""
        pass
