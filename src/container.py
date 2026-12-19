"""
Composition Root e Container di Dependency Injection per Finance Tracker.
Costruisce gli adapter concreti e li inietta nei rispettivi Use Case del Core.
"""

from pathlib import Path
from config import DATABASE_PATH, BACKUP_DIR, EXCEL_TEMPLATE_PATH, PATRIMONIO_XLSX_PATH
from src.adapters.outbound.persistence.sqlite_transaction_repo import SqliteTransactionRepository
from src.adapters.outbound.persistence.sqlite_analytics_repo import SqliteAnalyticsRepository
from src.adapters.outbound.persistence.sqlite_income_repo import SqliteIncomeRepository
from src.adapters.outbound.persistence.sqlite_patrimonio_repo import SqlitePatrimonioRepository
from src.adapters.outbound.persistence.sqlite_portfolio_repo import SqlitePortfolioRepository
from src.adapters.outbound.persistence.sqlite_recurring_repo import SqliteRecurringRepository
from src.adapters.outbound.market_data.market_price_adapter import MarketPriceAdapter
from src.adapters.outbound.security.win32_vault_adapter import WindowsVaultAdapter
from src.adapters.outbound.storage.local_backup_storage import LocalBackupStorageAdapter
from src.core.usecases.record_quick_entry_usecase import RecordQuickEntryUseCase
from src.core.usecases.update_transaction_usecase import UpdateTransactionUseCase
from src.core.usecases.reconcile_credits_usecase import ReconcileCreditsFifoUseCase
from src.core.usecases.audit_integrity_usecase import AuditIntegrityUseCase
from src.core.usecases.backup_database_usecase import BackupDatabaseUseCase
from src.core.usecases.ingest_broker_csv_usecase import IngestBrokerCsvUseCase
from src.core.usecases.ingest_fineco_movements_usecase import IngestFinecoMovementsUseCase
from src.core.usecases.calculate_net_worth_usecase import CalculateNetWorthUseCase
from src.core.usecases.ingest_patrimonio_usecase import IngestPatrimonioUseCase
from src.core.usecases.quantitative_analytics_usecase import QuantitativeAnalyticsUseCase
from src.core.usecases.detect_leakage_usecase import DetectLeakageUseCase
from src.core.usecases.recurring_transactions_usecase import RecurringTransactionsUseCase


class Container:
    """
    Composition Root dell'architettura esagonale: istanzia gli adapter concreti e li inietta
    nei casi d'uso tramite porte astratte, consentendo test unitari isolati su database temporanei.
    """

    def __init__(self, db_path: Path = DATABASE_PATH, backup_dir: Path = BACKUP_DIR):
        self.db_path = db_path
        self.backup_dir = backup_dir

        # SqliteTransactionRepository implementa sia ITransactionRepository che IAccountRepository
        # condividendo lo stesso confine di persistenza per conti e movimenti
        self.tx_repo = SqliteTransactionRepository(self.db_path)
        self.account_repo = self.tx_repo
        self.portfolio_repo = SqlitePortfolioRepository(self.db_path)
        self.income_repo = SqliteIncomeRepository(self.db_path)
        self.recurring_repo = SqliteRecurringRepository(self.db_path)
        self.patrimonio_repo = SqlitePatrimonioRepository(self.db_path)
        self.analytics_repo = SqliteAnalyticsRepository(self.db_path)
        self.market_price_adapter = MarketPriceAdapter(self.db_path)
        self.vault_adapter = WindowsVaultAdapter()
        self.storage_adapter = LocalBackupStorageAdapter(self.db_path, self.backup_dir)

        self.quick_entry_usecase = RecordQuickEntryUseCase(self.tx_repo, self.account_repo)
        self.update_transaction_usecase = UpdateTransactionUseCase(
            self.tx_repo,
            self.account_repo,
            self.income_repo,
        )
        self.reconcile_usecase = ReconcileCreditsFifoUseCase(self.tx_repo)
        self.audit_usecase = AuditIntegrityUseCase(self.tx_repo)
        self.backup_usecase = BackupDatabaseUseCase(self.storage_adapter, self.vault_adapter)
        self.ingest_broker_csv_usecase = IngestBrokerCsvUseCase(
            self.portfolio_repo,
            market_price_adapter=self.market_price_adapter,
        )
        self.ingest_fineco_movements_usecase = IngestFinecoMovementsUseCase(
            self.portfolio_repo,
            patrimonio_repo=self.patrimonio_repo,
            market_price_adapter=self.market_price_adapter,
            db_path=self.db_path,
        )
        self.net_worth_usecase = CalculateNetWorthUseCase(self.analytics_repo, self.portfolio_repo)
        self.ingest_patrimonio_usecase = IngestPatrimonioUseCase(
            self.patrimonio_repo,
            self.vault_adapter,
            default_file_path=PATRIMONIO_XLSX_PATH,
            fallback_file_path=EXCEL_TEMPLATE_PATH,
        )
        self.quantitative_analytics_usecase = QuantitativeAnalyticsUseCase(
            self.analytics_repo,
            market_data_adapter=self.market_price_adapter,
        )
        self.detect_leakage_usecase = DetectLeakageUseCase()
        self.recurring_usecase = RecurringTransactionsUseCase(self.recurring_repo)


# Singleton condiviso dagli entry point CLI e dalla dashboard Streamlit in produzione
default_container = Container()
