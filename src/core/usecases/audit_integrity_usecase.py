"""
Caso d'uso per l'audit di consistenza contabile, unicità crittografica e integrità referenziale.
"""

from src.core.domain.models import AuditReport
from src.core.ports.transaction_repository import ITransactionRepository


class AuditIntegrityUseCase:
    def __init__(self, tx_repo: ITransactionRepository):
        self.tx_repo = tx_repo

    def execute(self) -> AuditReport:
        return self.tx_repo.get_audit_report()
