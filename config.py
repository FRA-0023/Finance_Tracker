"""
Configurazione dell'infrastruttura di gestione finanziaria locale.
Definisce percorsi, categorie canoniche e parametri di sicurezza.
"""

from pathlib import Path
import os

# Isola le sessioni demo su dev_mock.db evitando scritture accidentali sul ledger di produzione
BASE_DIR = Path(__file__).resolve().parent
IS_DEV_MODE = os.getenv("FINANCE_TRACKER_DEV_MODE") == "1"
if IS_DEV_MODE:
    DATABASE_PATH = BASE_DIR / "dev_mock.db"
else:
    DATABASE_PATH = BASE_DIR / "finance.db"
SCHEMA_PATH = BASE_DIR / "schema.sql"
BACKUP_DIR = BASE_DIR / "backups"

# Percorso predefinito per la replica cloud dei backup cifrati
ONEDRIVE_DIR = os.getenv("OneDrive")
DEFAULT_SECONDARY_BACKUP_DIR = (Path(ONEDRIVE_DIR) / "FinanceTracker_Backups") if ONEDRIVE_DIR else None

# Finestra di ritenzione a doppio vincolo (numero e giorni) per bilanciare disaster recovery e spazio su OneDrive
BACKUP_KEEP_LAST = 5
BACKUP_RETENTION_DAYS = 14

# Percorsi Excel sovrascrivibili via env per adattarsi a postazioni diverse senza modificare il sorgente
EXCEL_TEMPLATE_PATH = Path(
    os.getenv("FINANCE_EXCEL_TEMPLATE_PATH", r"C:\Documenti\DOCUMENTI CALC\Gestion Patrimoniale Standard.xlsx")
)
EXCEL_SOURCE_DIR = Path(
    os.getenv("FINANCE_EXCEL_SOURCE_DIR", r"C:\Documenti\DOCUMENTI CALC")
)
_PATRIMONIO_ENV = os.getenv("FINANCE_PATRIMONIO_XLSX")
PATRIMONIO_XLSX_PATH = Path(_PATRIMONIO_ENV) if _PATRIMONIO_ENV else EXCEL_TEMPLATE_PATH

# Tassonomia canonica condivisa tra importazione storica e inserimento rapido per evitare categorie duplicate
DEFAULT_CATEGORIES = [
    {"nome": "Cibo", "macrocategoria": "Necessità"},
    {"nome": "Carburante", "macrocategoria": "Trasporti"},
    {"nome": "Casa", "macrocategoria": "Spese Fisse"},
    {"nome": "Trasporto", "macrocategoria": "Trasporti"},
    {"nome": "Salute", "macrocategoria": "Necessità"},
    {"nome": "Barbiere", "macrocategoria": "Cura Personale"},
    {"nome": "Vestiti", "macrocategoria": "Personale"},
    {"nome": "Libri", "macrocategoria": "Formazione"},
    {"nome": "Tecnologia", "macrocategoria": "Strumenti"},
    {"nome": "Cartoleria", "macrocategoria": "Materiali"},
    {"nome": "Svago", "macrocategoria": "Tempo Libero"},
    {"nome": "Viaggi", "macrocategoria": "Tempo Libero"},
    {"nome": "Tasse/Commissioni", "macrocategoria": "Oneri Finanziari"},
    {"nome": "Altro", "macrocategoria": "Varie"},
]

# Conti iniziali minimi per garantire un target valido ai movimenti senza specificazione esplicita
DEFAULT_ACCOUNTS = [
    {"nome": "Conto Principale", "istituto": "Banca Ordinaria", "valuta": "EUR", "saldo_iniziale": 0.00},
    {"nome": "Portafoglio Contanti", "istituto": "Cassa", "valuta": "EUR", "saldo_iniziale": 0.00},
    {"nome": "Conto Investimenti", "istituto": "Broker", "valuta": "EUR", "saldo_iniziale": 0.00},
]
