# Architettura di Sistema: Finance Tracker OS

Questo documento descrive l'architettura software di **Finance Tracker OS**, progettata secondo il pattern **Hexagonal Architecture (Ports & Adapters)** e principi di **Domain-Driven Design (DDD)**.

---

## 1. Principi Architetturali

1. **Isolamento del Core Domain (`src/core/`)**:
   Il package `src/core/` ospita logica di business pura, entità di dominio e regole contabili deterministiche. Le dipendenze esterne restano confinate negli adapter: il dominio si appoggia alla standard library Python (`dataclasses`, `enum`, `decimal`, `abc`, `typing`, `datetime`, `hashlib`).
2. **Disaccoppiamento tramite Porte (`src/core/ports/`)**:
   Ogni interazione con database relazionali, file system o credential vault passa attraverso classi base astratte (`ABC`).
3. **Adattatori Pluggabili (`src/adapters/`)**:
   Le implementazioni infrastrutturali concrete risiedono in `src/adapters/outbound/` e dipendono dalle interfacce di `src/core/ports/`. SQLite o Windows Credential Manager possono essere sostituiti senza alterare gli Use Case applicativi.
4. **Composition Root (`src/container.py`)**:
   `Container` istanzia gli adapter concreti (configurati su `DATABASE_PATH` e `BACKUP_DIR` da `config.py`) e li inietta nei costruttori degli Use Case esposti tramite `default_container`.
5. **Facade CLI e Compatibilità Operativa**:
   Gli script nella radice del repository (`quick_entry.py`, `backup.py`, `audit_database.py`, `reconcile_credits.py`, `dashboard.py`) agiscono da Inbound Adapter e preservano la compatibilità con gli scheduler di sistema (`scripts/register_backup_task.ps1`) e con l'uso diretto da terminale.

---

## 2. Mappa della Struttura Modulare

```text
Finance_Tracker/
├── src/
│   ├── core/
│   │   ├── domain/                         # Entità pure, Enums e Value Objects
│   │   │   ├── exceptions.py               # Eccezioni di dominio (es. AuthenticationFailedError)
│   │   │   └── models.py                   # Transazione, Conto, Categoria, Ricorrenza, Posizione
│   │   │
│   │   ├── ports/                          # Interfacce astratte (ABC)
│   │   │   ├── account_repository.py       # IAccountRepository
│   │   │   ├── analytics_repository.py     # IAnalyticsRepository
│   │   │   ├── backup_storage_port.py      # IBackupStoragePort
│   │   │   ├── income_repository.py        # IIncomeRepository
│   │   │   ├── patrimonio_repository.py    # IPatrimonioRepository
│   │   │   ├── portfolio_repository.py     # IPortfolioRepository
│   │   │   ├── recurring_repository.py     # IRecurringRepository
│   │   │   ├── transaction_repository.py   # ITransactionRepository
│   │   │   └── vault_port.py               # IVaultPort
│   │   │
│   │   └── usecases/                       # Logica applicativa disaccoppiata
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
│   │       └── ingest_broker/              # Sotto-moduli di parsing e quadratura broker
│   │           ├── file_reader.py          # Lettura unificata Excel e CSV
│   │           ├── instrument_catalog.py   # Mappatura ISIN e rilevazione asset class
│   │           ├── operation_values.py     # Classificazione tipo e quadratura aritmetica
│   │           └── value_parsing.py        # Parsing deterministico importi e date
│   │
│   ├── adapters/
│   │   ├── inbound/                        # Package per controller di ingresso
│   │   └── outbound/                       # Adattatori infrastrutturali
│   │       ├── market_data/                # MarketPriceAdapter (cache TTL + quotazioni)
│   │       ├── persistence/                # Repository SQLite (transazioni, portafoglio,
│   │       │                               # analytics, entrate, patrimonio, ricorrenze)
│   │       ├── security/                   # WindowsVaultAdapter (Win32 Advapi32.dll)
│   │       └── storage/                    # LocalBackupStorageAdapter (snapshot + retention)
│   │
│   ├── ui/                                 # Presentation Layer Streamlit
│   │   ├── theme.py                        # Palette Obsidian/Slate, CSS, helper Plotly e Privacy
│   │   ├── dialogs/                        # Modali operative (transazioni, saldi, ricorrenze)
│   │   └── tabs/                           # Renderer per singola scheda funzionale
│   │       ├── overview_tab.py             # Stato mese, coda ricorrenze, liquidità, flussi
│   │       ├── income_tab.py               # Sorgenti di entrata, HHI e Wealth Wedge
│   │       ├── expenses_tab.py             # Categorie, Pareto e rilevazione leakage/canoni
│   │       ├── credits_tab.py              # Partitario crediti e aging per controparte
│   │       ├── analytics_tab.py            # Audit quantitativo, stress test, solvibilità
│   │       ├── transactions_tab.py         # Registro ricercabile, paginato ed esportabile
│   │       └── investments/                # Scheda Patrimonio & Investimenti
│   │           ├── snapshot.py             # KPI e ripartizione patrimonio netto
│   │           ├── positions.py            # Tabella posizioni con Total Return
│   │           ├── portfolio_split.py      # Ripartizione percentuale per strumento
│   │           ├── import_forms.py         # Upload estratti broker e inserimento manuale
│   │           └── historical.py           # Serie storiche pluriennali
│   │
│   ├── reports/                            # Engine di reportistica HTML vettoriale
│   │   ├── chart_builder.py                # Generazione grafici interattivi Plotly
│   │   ├── data_loader.py                  # Interrogazione viste analitiche e calcolo KPI
│   │   └── html_template.py                # Compilazione documento HTML standalone
│   │
│   └── container.py                        # Dependency Injection Composition Root
│
├── scripts/
│   ├── create_shortcut.py                  # Creazione collegamento desktop
│   ├── register_backup_task.ps1            # Registrazione task schedulato Windows
│   ├── run_backup.ps1                      # Esecuzione backup cifrato
│   └── start_dashboard.ps1                 # Launcher PowerShell per dashboard locale
├── tests/                                  # Suite pytest (unit, integrazione, AppTest UI)
├── config.py                               # Configurazione percorsi, dev mode e retention
├── db.py                                   # Connessione SQLite, transazioni e init_db()
├── schema.sql                              # DDL Relazionale SQLite (WAL, viste, vincoli)
├── dashboard.py                            # Streamlit Web UI (Inbound Adapter)
├── generate_dev_mock_db.py                 # Generatore database sintetico dev_mock.db
├── generate_report.py                      # Generatore report HTML Plotly
├── report_cli.py                           # Riepilogo tabellare da terminale
├── quick_entry.py                          # CLI Ingestion Facade
├── backup.py                               # CLI Backup & Disaster Recovery Facade
├── import_patrimonio.py                    # CLI Ingestione Stato Patrimoniale Excel
├── ingest_investimenti.py                  # CLI Ingestione estratti broker
├── audit_database.py                       # CLI Audit integrità relazionale
├── reconcile_credits.py                    # CLI Riconciliazione FIFO crediti
├── normalize_counterparties.py             # Normalizzazione controparti storiche
└── migrate_excel.py                        # Migrazione fogli storici Excel
```

---

## 3. Persistenza, Sicurezza e Flusso Dati

### A. Modello Relazionale SQLite (WAL)
- `schema.sql` abilita `PRAGMA foreign_keys = ON` e imposta vincoli `CHECK` su importi, tipologie di movimento (`entrata`, `spesa`, `investimento`, `credito`, `rimborso_credito`, `beneficienza`, `debito`, `rimborso_debito`) e integrità tra categorie e controparti.
- Le viste analitiche (`v_andamento_patrimoniale`, `v_stato_crediti`) consolidano in SQL il saldo progressivo di cassa e il residuo per partita creditoria.
- In modalità sviluppo (`FINANCE_TRACKER_DEV_MODE=1`), `config.py` indirizza tutte le dipendenze su `dev_mock.db`, isolando l'ambiente di test dal database principale `finance.db`.

### B. Sicurezza del Vault e Backup Cifrati
- `WindowsVaultAdapter` interfaccia le API native Win32 (`Advapi32.dll`: `CredReadW`, `CredWriteW`, `CredDeleteW`) e verifica la passphrase tramite confronto a tempo costante (`hmac.compare_digest`).
- `BackupDatabaseUseCase` esegue lo snapshot consistente del database, comprime il dump SQL con gzip (livello 9) e cifra il payload con AES-256-GCM derivando una chiave a 256 bit via PBKDF2-HMAC-SHA256 (600.000 iterazioni, salt casuale da 16 byte, nonce da 12 byte).
- `LocalBackupStorageAdapter` applica la politica di rotazione configurata (`BACKUP_KEEP_LAST = 5`, `BACKUP_RETENTION_DAYS = 14`) ed effettua il ripristino atomico preservando un salvataggio `.bak_pre_restore`.

### C. Moduli Applicativi Principali
- **Ingestione Broker (`IngestBrokerCsvUseCase`)**: elabora tracciati Excel e CSV, calcola il `source_hash` SHA-256 per idempotenza e aggiorna posizioni e Prezzo Medio di Carico (PMC).
- **Riconciliazione Crediti (`ReconcileCreditsFifoUseCase`)**: abbina i rimborsi alle partite aperte in ordine cronologico FIFO.
- **Patrimonio Netto & Risk Analytics (`CalculateNetWorthUseCase`, `QuantitativeAnalyticsUseCase`)**: integra liquidità, controvalore di mercato del portafoglio, beni materiali, crediti e passività, calcolando concentrazione HHI, stress test macro e proiezioni di cassa.
- **Ricorrenze & Leakage (`RecurringTransactionsUseCase`, `DetectLeakageUseCase`)**: rileva canoni attivi dallo storico spese e popola la coda di approvazione esplicita nella scheda Panoramica.
