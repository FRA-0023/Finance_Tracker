# Finance Tracker OS

[![Python](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://www.python.org/)
[![Database](https://img.shields.io/badge/Database-SQLite%20WAL-lightgrey.svg)](https://www.sqlite.org/)
[![UI](https://img.shields.io/badge/UI-Streamlit%20Modular-blue.svg)](https://streamlit.io/)
[![Architecture](https://img.shields.io/badge/Architecture-Hexagonal%20%2F%20Ports%20%26%20Adapters-orange.svg)](#architecture--design)
[![Security](https://img.shields.io/badge/Security-AES--256--GCM%20%7C%20PBKDF2-green.svg)](#security--cryptography)
[![License](https://img.shields.io/badge/License-MIT-purple.svg)](LICENSE)

Offline-first personal finance operating system built on Hexagonal Architecture (Ports & Adapters). Replaces multi-sheet spreadsheets with a relational SQLite WAL ledger, deterministic SHA-256 idempotency (`source_hash`), FIFO credit reconciliation, client-side AES-256-GCM encrypted backups, and a modular Streamlit dashboard.

---

## 1. Design Goals

Personal accounting workflows break down along three common failure modes:

1. **Spreadsheet Drift:** Multi-tab workbooks accumulate broken cross-sheet links, manual copy-paste errors, and missing referential constraints.
2. **External Data Exposure:** Commercial Open Banking aggregators require sharing banking credentials and transaction histories with third-party servers.
3. **Probabilistic Ledger Errors:** Delegating numeric parsing or balance reconciliation to generative models introduces silent arithmetic discrepancies.

**Finance Tracker OS** addresses each constraint through deterministic local execution:

- **Local Relational Storage:** Standalone SQLite engine running in Write-Ahead Logging (WAL) mode with enforced foreign keys and `CHECK` constraints (`schema.sql`).
- **Deterministic Accounting:** Transaction parsing, weighted average cost basis (PMC), FIFO credit clearing, and net worth consolidation run strictly in typed Python and SQL views.
- **Zero-Plaintext Backup Vault:** Passphrases reside in the Windows Credential Manager (`Advapi32.dll`), protecting gzip-compressed SQL dumps encrypted with PBKDF2-HMAC-SHA256 (600,000 iterations) and AES-256-GCM.

---

## 2. Architecture & Repository Structure

The codebase separates pure domain rules (`src/core/`) from infrastructure adapters (`src/adapters/`) and presentation (`src/ui/`), wired together through the composition root in `src/container.py`. See [ARCHITECTURE.md](ARCHITECTURE.md) for detailed layer contracts.

```text
Finance_Tracker/
├── src/
│   ├── core/
│   │   ├── domain/                         # Pure entities, enums, and domain exceptions
│   │   │   ├── exceptions.py
│   │   │   └── models.py
│   │   ├── ports/                          # Abstract port interfaces (ABCs)
│   │   │   ├── account_repository.py
│   │   │   ├── analytics_repository.py
│   │   │   ├── backup_storage_port.py
│   │   │   ├── income_repository.py
│   │   │   ├── patrimonio_repository.py
│   │   │   ├── portfolio_repository.py
│   │   │   ├── recurring_repository.py
│   │   │   ├── transaction_repository.py
│   │   │   └── vault_port.py
│   │   └── usecases/                       # Decoupled application orchestration
│   │       ├── audit_integrity_usecase.py
│   │       ├── backup_database_usecase.py
│   │       ├── calculate_net_worth_usecase.py
│   │       ├── detect_leakage_usecase.py
│   │       ├── ingest_broker_csv_usecase.py
│   │       ├── ingest_patrimonio_usecase.py
│   │       ├── quantitative_analytics_usecase.py
│   │       ├── reconcile_credits_usecase.py
│   │       ├── record_quick_entry_usecase.py
│   │       ├── recurring_transactions_usecase.py
│   │       ├── update_transaction_usecase.py
│   │       └── ingest_broker/              # Broker extract parsing and validation
│   ├── adapters/
│   │   ├── inbound/                        # Inbound adapter package
│   │   └── outbound/                       # Concrete infrastructure implementations
│   │       ├── market_data/                # MarketPriceAdapter (cached + live feeds)
│   │       ├── persistence/                # SQLite repository implementations
│   │       ├── security/                   # WindowsVaultAdapter (Win32 Advapi32.dll)
│   │       └── storage/                    # LocalBackupStorageAdapter + rotation
│   ├── ui/                                 # Modular Streamlit presentation layer
│   │   ├── theme.py                        # Obsidian/Slate tokens, CSS, Plotly styling
│   │   ├── dialogs/                        # Modal dialogs (create/edit tx, balances, rules)
│   │   └── tabs/                           # View controllers per functional area
│   │       ├── overview_tab.py
│   │       ├── income_tab.py
│   │       ├── expenses_tab.py
│   │       ├── credits_tab.py
│   │       ├── analytics_tab.py
│   │       ├── transactions_tab.py
│   │       └── investments/                # Snapshot, positions, split, import, history
│   ├── reports/                            # Standalone HTML/Plotly report generator
│   └── container.py                        # Dependency Injection composition root
├── scripts/
│   ├── create_shortcut.py                  # Desktop shortcut helper
│   ├── register_backup_task.ps1            # Windows Task Scheduler registration
│   ├── run_backup.ps1                      # Encrypted backup runner
│   └── start_dashboard.ps1                 # PowerShell Streamlit launcher
├── tests/                                  # Unit, integration, and Streamlit AppTest suite
├── config.py                               # Paths, default accounts/categories, retention
├── db.py                                   # SQLite connection helpers and schema bootstrap
├── schema.sql                              # SQLite DDL schema, views, and constraints
├── dashboard.py                            # Streamlit entrypoint and vault gate
├── quick_entry.py                          # CLI quick-entry transaction parser
├── backup.py                               # CLI backup, restore, and vault key utility
├── audit_database.py                       # CLI ledger integrity check
├── reconcile_credits.py                    # CLI FIFO credit settlement engine
├── import_patrimonio.py                    # CLI balance sheet snapshot ingester
├── ingest_investimenti.py                  # CLI broker CSV/Excel ingester
├── normalize_counterparties.py             # Historical counterparty normalizer
├── migrate_excel.py                        # Legacy Excel migration utility
├── generate_report.py                      # HTML report CLI adapter
├── report_cli.py                           # Terminal summary report CLI
└── generate_dev_mock_db.py                 # Synthetic demo database generator
```

---

## 3. Core Capabilities

### A. Broker & PAC Ingestion
- Parses brokerage extracts (Excel and CSV) with automatic header detection and delimiter inference (`src/core/usecases/ingest_broker/`).
- Enforces idempotent ingestion using deterministic SHA-256 `source_hash` digests to prevent duplicate entries across re-imports.
- Computes Weighted Average Cost Basis (PMC), dividend inflows, live market valuations, and total return per position.

### B. FIFO Credit & Debt Reconciliation
- Pairs incoming reimbursements (`rimborso_credito`) against open receivables (`credito`) in chronological First-In, First-Out order (`reconcile_credits_usecase.py`).
- Tracks partial settlements, open balances per counterparty, and settlement aging inside both CLI (`reconcile_credits.py`) and dashboard views (`credits_tab.py`).

### C. Consolidated Balance Sheet & Quantitative Risk
- Combines transaction cash flows with annual balance sheet snapshots (`saldi_patrimonio_annuali`) covering bank accounts, physical cash, securities, and liabilities.
- Evaluates liquidity concentration (Herfindahl-Hirschman Index), debt coverage ratio, macro stress scenarios, and expenditure elasticity (`quantitative_analytics_usecase.py`).

### D. Encrypted Backup & Recovery
- Exports consistent SQLite snapshots compressed with gzip and encrypted via AES-256-GCM using a 256-bit key derived from the master passphrase (PBKDF2-HMAC-SHA256, 600,000 iterations, 16-byte random salt, 12-byte random nonce).
- Enforces configurable retention (`BACKUP_KEEP_LAST = 5`, `BACKUP_RETENTION_DAYS = 14` in `config.py`) across primary local backups and optional secondary cloud-synced directories.

---

## 4. Quickstart (Demo & Local Setup)

### Prerequisites
- Python 3.11+
- SQLite 3.35+

### 1. Clone and Install Dependencies
```bash
git clone https://github.com/FRA-0023/Finance_Tracker.git
cd Finance_Tracker
python -m pip install -r requirements.txt
```
*(Optional: copy `.env.template` to `.env` to override paths or enable headless backup keys.)*

### 2. Store a Master Passphrase in the OS Credential Vault
The dashboard login gate and encrypted backup CLI authenticate against the master passphrase stored in Windows Credential Manager (or via the `FINANCE_BACKUP_KEY` environment variable on Linux/macOS):
```bash
python backup.py --store-key
```
*(Passphrases require at least 8 characters. On Windows, credentials are stored via `Advapi32.dll` under target `FinanceTracker_MasterPassphrase`.)*

### 3. Quickstart with the Demo Database
Generate a synthetic, isolated sandbox database (`dev_mock.db`) containing sample accounts, transactions, ETF positions, credits, and recurring rules:
```bash
python generate_dev_mock_db.py
```

Launch the Streamlit dashboard in Demo Mode (`FINANCE_TRACKER_DEV_MODE=1` routes all reads and writes to `dev_mock.db`):

**Windows (PowerShell):**
```powershell
$env:FINANCE_TRACKER_DEV_MODE="1"
streamlit run dashboard.py
```

**Linux / macOS (Bash):**
```bash
FINANCE_TRACKER_DEV_MODE=1 streamlit run dashboard.py
```

### 4. Run with Docker
Build and run the non-root container image:
```bash
docker build -t finance-tracker .
docker run --rm -p 8501:8501 -e FINANCE_TRACKER_DEV_MODE=1 -v "${PWD}/data:/app/data" finance-tracker
```

### 4. Initialize a Clean Production Ledger
To start with an empty personal database (`finance.db`) instead of demo data:
```bash
python -c "import db; db.init_db(); print('Database schema initialized.')"
streamlit run dashboard.py
```
Or use the PowerShell launcher:
```powershell
powershell -ExecutionPolicy Bypass -File scripts/start_dashboard.ps1
```

If `dashboard.py` starts before a database file exists, it displays an onboarding panel showing the exact initialization commands instead of raising an unhandled SQLite error.

---

## 5. Daily CLI Operations

- **Quick Entry:** `python quick_entry.py "spesa 15.00 pranzo"`
- **Integrity Audit:** `python audit_database.py`
- **FIFO Credit Reconciliation:** `python reconcile_credits.py --apply`
- **Encrypted Backup:** `python backup.py --backup`
- **Encrypted Restore:** `python backup.py --restore backups/<snapshot>.enc --target finance.db`

---

## 6. Testing

Install development tooling (`pytest`, `ruff`, `mypy`):
```bash
python -m pip install -r requirements-dev.txt
```

The repository includes **48 automated tests** covering encrypted backup/restore, leakage detection, Fineco and broker ingestion, liquidity sync, market price caching, quantitative analytics, recurring rules, search, and Streamlit `AppTest` UI flows.

Seed `dev_mock.db` and run the full suite:
```bash
python generate_dev_mock_db.py
```

**Windows (PowerShell):**
```powershell
$env:FINANCE_TRACKER_DEV_MODE="1"
pytest -q --tb=short
```

**Linux / macOS (Bash):**
```bash
FINANCE_TRACKER_DEV_MODE=1 pytest -q --tb=short
```

Run static checks matching CI:
```bash
python -m compileall -q .
ruff check .
mypy --platform linux .
```

---

## 7. Security & Privacy Architecture

- **Offline Execution:** Accounting, portfolio analytics, and encrypted backups run locally on the host machine. Outbound network calls occur solely for optional market price cache refreshes when online.
- **Privacy Mode:** Toggleable balance masking (`hide_balances` session state) replaces monetary values and chart hover amounts across KPI cards, tables, and Plotly figures with `•••• €`.
- **Atomic Restore Safety:** `LocalBackupStorageAdapter.restore_snapshot()` verifies SQLite integrity before swapping and preserves a `.bak_pre_restore` copy of the prior database.

---

## Release Scope & Disclaimer

This software is released **as-is** under the **MIT License** ([LICENSE](LICENSE)) without warranties, financial advice guarantees, or SLA commitments. Verify local backups and reconciliation outputs before relying on them for accounting decisions.

## Author
**Francesco Colombini**
- GitHub: [@FRA-0023](https://github.com/FRA-0023)
- LinkedIn: [francescocolombini](https://www.linkedin.com/in/francescocolombini/)
