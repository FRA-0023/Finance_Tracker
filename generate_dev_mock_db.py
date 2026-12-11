"""
Generatore deterministico di database SQLite fittizio (dev_mock.db) per test di interfaccia e sviluppo UI.
Garantisce la totale separazione tra dati reali di produzione e dati di preview.
"""

from datetime import date, timedelta
from decimal import Decimal
import hashlib
from pathlib import Path
import sqlite3

BASE_DIR = Path(__file__).resolve().parent
MOCK_DB_PATH = BASE_DIR / "dev_mock.db"
SCHEMA_PATH = BASE_DIR / "schema.sql"


def generate_mock_database():
    if MOCK_DB_PATH.exists():
        MOCK_DB_PATH.unlink()

    conn = sqlite3.connect(str(MOCK_DB_PATH))
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")

    # 1. Applicazione schema DDL
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    conn.executescript(schema_sql)

    cur = conn.cursor()

    # 2. Inserimento Conti Fittizi
    conti = [
        (1, "Banca Alpha (Demo)", "Banca Tradizionale", "EUR", 0.00, 1),
        (2, "Fintech Beta (Demo)", "Conto Online", "EUR", 0.00, 1),
        (3, "Cassa Contanti (Demo)", "Cassa Fisica", "EUR", 0.00, 1),
    ]
    cur.executemany("INSERT OR IGNORE INTO conti (id, nome, istituto, valuta, saldo_iniziale, attivo) VALUES (?, ?, ?, ?, ?, ?);", conti)

    # 3. Inserimento Categorie Standard
    categories = [
        (1, "Cibo", "Necessità", 1),
        (2, "Carburante", "Trasporti", 1),
        (3, "Casa", "Spese Fisse", 1),
        (4, "Trasporto", "Trasporti", 1),
        (5, "Salute", "Necessità", 1),
        (6, "Barbiere", "Cura Personale", 1),
        (7, "Vestiti", "Personale", 1),
        (8, "Libri", "Formazione", 1),
        (9, "Tecnologia", "Strumenti", 1),
        (10, "Svago", "Tempo Libero", 1),
        (11, "Tasse/Commissioni", "Oneri Finanziari", 1),
        (12, "Altro", "Varie", 1),
    ]
    cur.executemany("INSERT OR IGNORE INTO categorie (id, nome, macrocategoria, attiva) VALUES (?, ?, ?, ?);", categories)

    # 4. Inserimento Transazioni Fittizie Sintetiche (2025 - 2026)
    mock_txs = []
    
    # Entrate mensili demo (controparte deve essere NULL per vincolo CHECK)
    for m in range(1, 15):
        d_m = date(2025, 1, 1) + timedelta(days=m * 30)
        h_str = f"entrata_{m}_{d_m.isoformat()}"
        sh = hashlib.sha256(h_str.encode()).hexdigest()
        mock_txs.append((
            d_m.isoformat(), 1, None, "entrata", 1250.00,
            None, f"Compenso consulenza demo mese {m}", sh
        ))

    # Spese mensili demo (controparte deve essere NULL, categoria_id obbligatoria)
    spese_defs = [
        (1, 35.50, "Spesa settimanale alimentari demo"),
        (2, 50.00, "Rifornimento carburante demo"),
        (3, 400.00, "Canone affitto fittizio"),
        (8, 28.00, "Acquisto manuale tecnico demo"),
        (9, 45.00, "Abbonamento software sviluppo"),
        (10, 60.00, "Cena e svago fittizio"),
    ]
    for m in range(1, 15):
        d_m = date(2025, 1, 10) + timedelta(days=m * 30)
        for cat_id, amt, desc in spese_defs:
            sh = hashlib.sha256(f"spesa_{m}_{cat_id}_{amt}".encode()).hexdigest()
            mock_txs.append((
                d_m.isoformat(), 1, cat_id, "spesa", amt,
                None, desc, sh
            ))

    # Crediti fittizi verso terzi e rimborsi parziali (controparte obbligatoria)
    sh_c1 = hashlib.sha256(b"credito_persona_alpha").hexdigest()
    mock_txs.append(("2025-06-15", 1, None, "credito", 300.00, "Persona Alpha (Demo)", "Anticipo spese viaggio demo", sh_c1))
    sh_r1 = hashlib.sha256(b"rimborso_persona_alpha").hexdigest()
    mock_txs.append(("2025-09-20", 1, None, "rimborso_credito", 150.00, "Persona Alpha (Demo)", "Rimborso parziale quota demo", sh_r1))

    cur.executemany("""
        INSERT INTO transazioni (data, conto_id, categoria_id, tipologia, importo, controparte, descrizione, source_hash)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
    """, mock_txs)

    # 5. Strumenti Finanziari & Operazioni Investimenti Demo
    strumenti = [
        (1, "SWDA", "IE00B4L5Y983", "iShares Core MSCI World (Demo)", "Azionario Globale"),
        (2, "EIMI", "IE00BKM4GZ66", "iShares Core EM IMI (Demo)", "Azionario Emergenti"),
        (3, "WITS", "IE00BM67HT60", "Xtrackers MSCI World IT (Demo)", "Azionario Tech"),
        (4, "HYS", "IE00B66F4759", "iShares High Yield Corp (Demo)", "Obbligazionario HY"),
        (5, "WHCS", "IE00BM67HK77", "Xtrackers World Health Care (Demo)", "Azionario Salute"),
        (6, "XIFE", "LU0328475792", "Xtrackers Infrastructure (Demo)", "Infrastrutture"),
    ]
    cur.executemany("INSERT OR IGNORE INTO strumenti_finanziari (id, ticker, isin, nome, asset_class) VALUES (?, ?, ?, ?, ?);", strumenti)

    operazioni = [
        (1, None, 1, "2025-03-05", "acquisto", 20.0, 95.00, 0.00, 1900.00),
        (2, None, 2, "2025-03-05", "acquisto", 40.0, 30.00, 0.00, 1200.00),
        (3, None, 3, "2025-03-05", "acquisto", 25.0, 50.00, 0.00, 1250.00),
        (4, None, 4, "2025-03-05", "acquisto", 15.0, 100.00, 0.00, 1500.00),
        (5, None, 5, "2025-03-05", "acquisto", 15.0, 40.00, 0.00, 600.00),
        (6, None, 6, "2025-03-05", "acquisto", 10.0, 45.00, 0.00, 450.00),
    ]
    cur.executemany("""
        INSERT INTO operazioni_investimenti (id, transazione_id, strumento_id, data, tipo_operazione, quote, prezzo_unitario, commissioni, totale)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
    """, operazioni)

    prezzi_mock = [
        (1, 102.50, "EUR", "2026-03-31 10:00:00"),
        (2, 33.20, "EUR", "2026-03-31 10:00:00"),
        (3, 58.40, "EUR", "2026-03-31 10:00:00"),
        (4, 99.80, "EUR", "2026-03-31 10:00:00"),
        (5, 44.10, "EUR", "2026-03-31 10:00:00"),
        (6, 48.00, "EUR", "2026-03-31 10:00:00"),
    ]
    cur.executemany("""
        INSERT OR REPLACE INTO prezzi_mercato (strumento_id, prezzo_corrente, valuta, data_aggiornamento)
        VALUES (?, ?, ?, ?);
    """, prezzi_mock)

    # 6. Saldi Patrimonio Annuali Demo (2025 e 2026)
    saldi = [
        (2025, "disponibilita_liquide", "Banca Alpha (Demo)", 3500.00, "2025-12-31", "mock_synthetic.xlsx"),
        (2025, "disponibilita_liquide", "Fintech Beta (Demo)", 1200.00, "2025-12-31", "mock_synthetic.xlsx"),
        (2025, "disponibilita_liquide", "Cassa Contanti (Demo)", 800.00, "2025-12-31", "mock_synthetic.xlsx"),
        (2025, "debiti", "Prestito Personale (Demo)", 5000.00, "2025-12-31", "mock_synthetic.xlsx"),
        (2026, "disponibilita_liquide", "Banca Alpha (Demo)", 4200.00, "2026-03-31", "mock_synthetic.xlsx"),
        (2026, "disponibilita_liquide", "Fintech Beta (Demo)", 1500.00, "2026-03-31", "mock_synthetic.xlsx"),
        (2026, "disponibilita_liquide", "Cassa Contanti (Demo)", 950.00, "2026-03-31", "mock_synthetic.xlsx"),
        (2026, "debiti", "Prestito Personale (Demo)", 5000.00, "2026-03-31", "mock_synthetic.xlsx"),
    ]
    cur.executemany("""
        INSERT INTO saldi_patrimonio_annuali (anno, sezione, voce, importo, data_rilevazione, source_file)
        VALUES (?, ?, ?, ?, ?, ?);
    """, saldi)

    # 7. Sorgenti Entrate Demo (per income_tab) — ordine colonne: (id, nome, natura, canale, attiva)
    sorgenti = [
        (1, "Consulenze Tech Alpha", "una_tantum", "consulenza_progetti", 1),
        (2, "Borsa Studio Fittizia", "ricorrente", "borse_studio", 1),
        (3, "Dividendi Portafoglio Demo", "capitale", "investimenti", 1),
    ]
    cur.executemany("INSERT OR IGNORE INTO sorgenti_entrate (id, nome, natura, canale, attiva) VALUES (?, ?, ?, ?, ?);", sorgenti)

    # 8. Regole Ricorrenti Demo per testare la coda di approvazione
    ricorrenze_demo = [
        ("Affitto Mensile (Demo)", "spesa", 400.00, 1, 3, None, "Canone affitto demo", "mensile", 1, "2026-10-01", "2026-10-01", "attiva"),
        ("Borsa Studio Mensile (Demo)", "entrata", 500.00, 1, None, 2, "Accredito mensile borsa studio demo", "mensile", 15, "2026-11-15", "2026-11-15", "attiva"),
    ]
    cur.executemany(
        """
        INSERT INTO ricorrenze (
            nome, tipologia, importo, conto_id, categoria_id, sorgente_id,
            descrizione, frequenza, giorno_ancora, data_inizio, prossima_data, stato
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        ricorrenze_demo,
    )

    conn.commit()
    conn.close()
    print("dev_mock.db generato con successo con soli dati fittizi sintetici.")


if __name__ == "__main__":
    generate_mock_database()
