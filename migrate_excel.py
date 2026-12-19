"""
Script deterministico per la migrazione dei dati storici da file Excel verso SQLite.
Utilizza ancore semantiche dinamiche per gestire le variazioni di riga nei fogli mensili,
calcola l'impronta crittografica source_hash per l'idempotenza ed esegue un audit di quadratura.
"""

import argparse
import getpass
import hashlib
import io
import re
import sqlite3
from datetime import datetime, date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any

import msoffcrypto
import openpyxl

import db
from config import EXCEL_TEMPLATE_PATH

# Mappa canonica per convertire i nomi dei fogli italiani nel numero del mese
MONTH_MAP = {
    "gennaio": 1,
    "febbraio": 2,
    "marzo": 3,
    "aprile": 4,
    "maggio": 5,
    "giugno": 6,
    "luglio": 7,
    "agosto": 8,
    "settembre": 9,
    "ottobre": 10,
    "novembre": 11,
    "dicembre": 12,
}


def parse_amount(val: Any, allow_negative: bool = True) -> Optional[Decimal]:
    """
    Estrae un valore monetario esatto come Decimal arrotondato al centesimo.
    Supporta valori negativi (es. rimborsi di crediti o storni).
    Restituisce None se la cella è vuota o il valore è pari a zero.
    """
    if val is None:
        return None
    if isinstance(val, (int, float)):
        dec = Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if dec == 0:
            return None
        return dec if (allow_negative or dec > 0) else None
    
    clean_str = re.sub(r"[^\d,\.-]", "", str(val)).strip()
    if not clean_str:
        return None
    
    if "," in clean_str and "." in clean_str:
        clean_str = clean_str.replace(".", "").replace(",", ".")
    elif "," in clean_str:
        clean_str = clean_str.replace(",", ".")
        
    try:
        dec = Decimal(clean_str).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if dec == 0:
            return None
        return dec if (allow_negative or dec > 0) else None
    except Exception:
        return None


def parse_date(val: Any, year: int, month: int) -> str:
    """
    Normalizza la data nel formato ISO standard YYYY-MM-DD.
    Supporta oggetti date/datetime, interi (giorno del mese) o stringhe.
    """
    if isinstance(val, (datetime, date)):
        return val.strftime("%Y-%m-%d")
    
    if isinstance(val, (int, float)):
        day = int(val)
        if 1 <= day <= 31:
            try:
                return date(year, month, day).strftime("%Y-%m-%d")
            except ValueError:
                pass
                
    if isinstance(val, str) and val.strip():
        s = val.strip()
        # Controllo formato giorno singolo
        if s.isdigit():
            day = int(s)
            if 1 <= day <= 31:
                try:
                    return date(year, month, day).strftime("%Y-%m-%d")
                except ValueError:
                    pass
        # Controllo formato dd/mm/yyyy o dd-mm-yyyy
        m_full = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$", s)
        if m_full:
            d, m, y = int(m_full.group(1)), int(m_full.group(2)), int(m_full.group(3))
            try:
                return date(y, m, d).strftime("%Y-%m-%d")
            except ValueError:
                pass
        # Controllo formato dd/mm
        m_partial = re.match(r"^(\d{1,2})[/-](\d{1,2})$", s)
        if m_partial:
            d, m = int(m_partial.group(1)), int(m_partial.group(2))
            try:
                return date(year, m, d).strftime("%Y-%m-%d")
            except ValueError:
                pass

    # Fallback predefinito: primo giorno del mese
    return date(year, month, 1).strftime("%Y-%m-%d")


def compute_source_hash(file_name: str, sheet: str, block: str, row: int, amount: Decimal, desc: str, dt: str) -> str:
    """
    Genera un hash deterministico SHA-256 univoco per ciascuna riga del foglio Excel.
    """
    payload = f"{file_name}|{sheet}|{block}|{row}|{amount}|{desc.strip()}|{dt}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def is_tot_label(val: Any) -> bool:
    """
    Riconosce etichette di totale in modo flessibile ('Tot', 'Totale', 'Tot.', 'Somma').
    """
    s = str(val or "").strip().lower()
    return s in ("tot", "tot.", "totale", "somma") or s.startswith("tot")


def find_block_boundaries(sheet, col_idx: int, label_keyword: str, tot_col_idx: int) -> Tuple[Optional[int], Optional[int], Optional[Decimal], str]:
    """
    Trova dinamicamente la riga iniziale dei dati e la riga del totale per un blocco.
    Ritorna: (riga_header_prezzo, riga_totale, valore_totale_excel, note_diagnostiche).
    """
    max_r = sheet.max_row or 100
    start_r = None
    for r in range(1, max_r + 1):
        v = str(sheet.cell(row=r, column=col_idx).value or '').strip().lower()
        if label_keyword in v:
            start_r = r
            break
            
    if not start_r:
        return None, None, None, f"Intestazione '{label_keyword}' non trovata"
        
    prezzo_r = None
    for r in range(start_r, min(start_r + 6, max_r + 1)):
        v = str(sheet.cell(row=r, column=col_idx).value or '').strip().lower()
        if v == 'prezzo':
            prezzo_r = r
            break
            
    if not prezzo_r:
        return None, None, None, f"Riga 'Prezzo' non trovata sotto '{label_keyword}'"
        
    tot_r = None
    # Parole chiave che indicano l'inizio della sezione successiva nel caso 'Tot' sia mancante
    next_section_keywords = ["crediti", "benefic", "invest", "spese", "entrate"]
    
    for r in range(prezzo_r + 1, max_r + 1):
        v_side = sheet.cell(row=r, column=tot_col_idx).value
        v_main = sheet.cell(row=r, column=col_idx).value
        
        # Controllo se la riga contiene l'etichetta di totale
        if is_tot_label(v_side) or is_tot_label(v_main):
            tot_r = r
            break
            
        # Protezione: arresta la scansione se incontra l'intestazione di un altro blocco
        v_main_str = str(v_main or "").strip().lower()
        if any(k in v_main_str for k in next_section_keywords if k != label_keyword):
            # Se trova la sezione successiva prima del totale, imposta il totale alla riga precedente
            tot_r = r - 1
            break
            
    tot_val = None
    note = "OK"
    if tot_r:
        raw_tot = sheet.cell(row=tot_r, column=col_idx).value
        tot_val = parse_amount(raw_tot)
        if tot_val is None:
            # Controllo di recupero: verifica se la formula del totale e' slittata alla riga adiacente (es. riga successiva)
            next_cand = sheet.cell(row=tot_r + 1, column=col_idx).value
            cand_tot = parse_amount(next_cand)
            if cand_tot is not None:
                tot_val = cand_tot
                note = f"Valore totale agganciato alla riga adiacente R{tot_r + 1}"
            else:
                tot_val = Decimal("0.00")
                note = f"Cella totale R{tot_r}C{col_idx} vuota o pari a 0"
    else:
        note = "Riga Totale non individuata"
        
    return prezzo_r, tot_r, tot_val, note


def extract_sheet_data(
    sheet,
    sheet_name: str,
    file_name: str,
    year: int,
    categories_map: Dict[str, int],
    default_account_id: int,
    debug: bool = False,
) -> Tuple[List[Dict[str, Any]], Dict[str, Tuple[Decimal, Decimal, str]]]:
    """
    Estrae tutte le transazioni dai cinque blocchi del foglio mensile ed esegue l'audit.
    Ritorna la lista di transazioni pronte per l'inserimento e il report dei totali.
    """
    month = MONTH_MAP.get(sheet_name.lower().strip())
    if not month:
        return [], {}

    records = []
    audit = {}

    # 1. Blocco SPESE (Colonna B: Prezzo, C: Oggetto, D: Tipo/Categoria, E: Data)
    spese_head, spese_tot_row, spese_excel_tot, spese_note = find_block_boundaries(sheet, col_idx=2, label_keyword="spese", tot_col_idx=1)
    somma_spese = Decimal("0.00")
    if spese_head and spese_tot_row:
        if debug:
            print(f"\n[DEBUG {sheet_name} -> SPESE] Intestazione R{spese_head}, Totale a R{spese_tot_row} (Excel: {spese_excel_tot} €)")
        for r in range(spese_head + 1, spese_tot_row):
            amt = parse_amount(sheet.cell(row=r, column=2).value)
            if amt:
                somma_spese += amt
                desc = str(sheet.cell(row=r, column=3).value or "").strip()
                tipo_raw = str(sheet.cell(row=r, column=4).value or "").strip().lower()
                dt = parse_date(sheet.cell(row=r, column=5).value, year, month)
                if debug:
                    print(f"  R{r:02d}: {amt:>8.2f} € | {tipo_raw:<15} | '{desc}'")
                
                cat_id = categories_map.get(tipo_raw, categories_map.get("altro"))
                # Riconciliazione automatica linee di trasporto censite sotto viaggi
                if tipo_raw == "viaggi" and any(kw in desc.lower() for kw in ["bus", "treno", "trenord", "volo", "voli", "aereo", "metro", "tram", "uber", "taxi", "railcard", "autostrada", "parcheggio", "bicicletta", "abbonamento", "biglietto"]):
                    cat_id = categories_map.get("trasporto", cat_id)
                h = compute_source_hash(file_name, sheet_name, "spesa", r, amt, desc, dt)
                
                records.append({
                    "data": dt,
                    "tipologia": "spesa",
                    "importo": float(amt),
                    "conto_id": default_account_id,
                    "categoria_id": cat_id,
                    "controparte": None,
                    "credito_origine_id": None,
                    "descrizione": desc or "Spesa",
                    "source_hash": h,
                })
        audit["spese"] = (spese_excel_tot or Decimal("0.00"), somma_spese, spese_note)

    # 2. Blocco ENTRATE (Colonna G: Prezzo, H: Oggetto, I: Data)
    ent_head, ent_tot_row, ent_excel_tot, ent_note = find_block_boundaries(sheet, col_idx=7, label_keyword="entrate", tot_col_idx=6)
    somma_entrate = Decimal("0.00")
    if ent_head and ent_tot_row:
        if debug:
            print(f"\n[DEBUG {sheet_name} -> ENTRATE] Intestazione R{ent_head}, Totale a R{ent_tot_row} (Excel: {ent_excel_tot} €)")
        for r in range(ent_head + 1, ent_tot_row):
            amt = parse_amount(sheet.cell(row=r, column=7).value)
            if amt:
                somma_entrate += amt
                desc = str(sheet.cell(row=r, column=8).value or "").strip()
                dt = parse_date(sheet.cell(row=r, column=9).value, year, month)
                if debug:
                    print(f"  R{r:02d}: {amt:>8.2f} € | '{desc}'")
                h = compute_source_hash(file_name, sheet_name, "entrata", r, amt, desc, dt)
                
                records.append({
                    "data": dt,
                    "tipologia": "entrata",
                    "importo": float(amt),
                    "conto_id": default_account_id,
                    "categoria_id": None,
                    "controparte": None,
                    "credito_origine_id": None,
                    "descrizione": desc or "Entrata",
                    "source_hash": h,
                })
        audit["entrate"] = (ent_excel_tot or Decimal("0.00"), somma_entrate, ent_note)

    # 3. Blocco INVESTIMENTI (Colonna G: Prezzo, H: Oggetto, I: Data)
    inv_head, inv_tot_row, inv_excel_tot, inv_note = find_block_boundaries(sheet, col_idx=7, label_keyword="invest", tot_col_idx=6)
    somma_invest = Decimal("0.00")
    if inv_head and inv_tot_row:
        if debug:
            print(f"\n[DEBUG {sheet_name} -> INVESTIMENTI] Intestazione R{inv_head}, Totale a R{inv_tot_row} (Excel: {inv_excel_tot} €)")
        for r in range(inv_head + 1, inv_tot_row):
            amt = parse_amount(sheet.cell(row=r, column=7).value)
            if amt:
                somma_invest += amt
                desc = str(sheet.cell(row=r, column=8).value or "").strip()
                dt = parse_date(sheet.cell(row=r, column=9).value, year, month)
                if debug:
                    print(f"  R{r:02d}: {amt:>8.2f} € | '{desc}'")
                h = compute_source_hash(file_name, sheet_name, "investimento", r, amt, desc, dt)
                
                records.append({
                    "data": dt,
                    "tipologia": "investimento",
                    "importo": float(amt),
                    "conto_id": default_account_id,
                    "categoria_id": None,
                    "controparte": None,
                    "credito_origine_id": None,
                    "descrizione": desc or "Investimento",
                    "source_hash": h,
                })
        audit["investimenti"] = (inv_excel_tot or Decimal("0.00"), somma_invest, inv_note)

    # 4. Blocco CREDITI (Colonna B: Prezzo, C: Oggetto, D: Verso, E: Data)
    cred_head, cred_tot_row, cred_excel_tot, cred_note = find_block_boundaries(sheet, col_idx=2, label_keyword="crediti", tot_col_idx=1)
    somma_crediti = Decimal("0.00")
    if cred_head and cred_tot_row:
        if debug:
            print(f"\n[DEBUG {sheet_name} -> CREDITI] Intestazione R{cred_head}, Totale a R{cred_tot_row} (Excel: {cred_excel_tot} €)")
        for r in range(cred_head + 1, cred_tot_row):
            amt = parse_amount(sheet.cell(row=r, column=2).value, allow_negative=True)
            if amt is not None:
                somma_crediti += amt
                desc = str(sheet.cell(row=r, column=3).value or "").strip()
                verso = str(sheet.cell(row=r, column=4).value or "").strip() or "Non specificata"
                dt = parse_date(sheet.cell(row=r, column=5).value, year, month)
                
                if amt > 0:
                    tipologia = "credito"
                    importo_db = float(amt)
                else:
                    tipologia = "rimborso_credito"
                    importo_db = float(abs(amt))
                    desc = f"Rimborso: {desc}" if desc else "Rimborso credito"
                    
                if debug:
                    print(f"  R{r:02d}: {amt:>8.2f} € -> {tipologia.upper()} ({importo_db:.2f} €) | Verso='{verso}' | '{desc}'")
                h = compute_source_hash(file_name, sheet_name, tipologia, r, abs(amt), desc, dt)
                
                records.append({
                    "data": dt,
                    "tipologia": tipologia,
                    "importo": importo_db,
                    "conto_id": default_account_id,
                    "categoria_id": None,
                    "controparte": verso,
                    "credito_origine_id": None,
                    "descrizione": desc,
                    "source_hash": h,
                })
        audit["crediti"] = (cred_excel_tot or Decimal("0.00"), somma_crediti, cred_note)

    # 5. Blocco BENEFICIENZA / REGALI (Colonna G: Prezzo, H: Oggetto, I: Data)
    ben_head, ben_tot_row, ben_excel_tot, ben_note = find_block_boundaries(sheet, col_idx=7, label_keyword="benefic", tot_col_idx=6)
    somma_benefic = Decimal("0.00")
    if ben_head and ben_tot_row:
        if debug:
            print(f"\n[DEBUG {sheet_name} -> BENEFICIENZA] Intestazione R{ben_head}, Totale a R{ben_tot_row} (Excel: {ben_excel_tot} €)")
        for r in range(ben_head + 1, ben_tot_row):
            amt = parse_amount(sheet.cell(row=r, column=7).value)
            if amt:
                somma_benefic += amt
                desc = str(sheet.cell(row=r, column=8).value or "").strip()
                dt = parse_date(sheet.cell(row=r, column=9).value, year, month)
                if debug:
                    print(f"  R{r:02d}: {amt:>8.2f} € | '{desc}'")
                h = compute_source_hash(file_name, sheet_name, "beneficienza", r, amt, desc, dt)
                
                records.append({
                    "data": dt,
                    "tipologia": "beneficienza",
                    "importo": float(amt),
                    "conto_id": default_account_id,
                    "categoria_id": None,
                    "controparte": None,
                    "credito_origine_id": None,
                    "descrizione": desc or "Beneficienza/Regalo",
                    "source_hash": h,
                })
        audit["beneficienza"] = (ben_excel_tot or Decimal("0.00"), somma_benefic, ben_note)

    return records, audit


def get_decrypted_bytes(file_path: Path) -> bytes:
    """
    Legge il file Excel e lo decifra in memoria RAM se protetto da password.
    """
    with open(file_path, "rb") as f:
        file_obj = msoffcrypto.OfficeFile(f)
        if file_obj.is_encrypted():
            print(f"Il file '{file_path.name}' e' protetto da crittografia Excel.")
            pwd = getpass.getpass("Inserisci la password di sblocco di Excel: ")
            try:
                file_obj.load_key(password=pwd)
                decrypted = io.BytesIO()
                file_obj.decrypt(decrypted)
                return decrypted.getvalue()
            except Exception as e:
                raise ValueError("Password errata o file compromesso.") from e
        f.seek(0)
        return f.read()


def open_workbook_securely(file_path: Path, data_only: bool = True):
    """
    Apre una cartella di lavoro Excel caricando il buffer decifrato in RAM.
    """
    raw_bytes = get_decrypted_bytes(file_path)
    return openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=data_only)


def inspect_formulas(file_path: Path, sheet_name: str) -> None:
    """
    Esegue un'analisi incrociata tra valori calcolati e formule grezze
    per chiarire la causa analitica esatta dei delta di quadratura.
    """
    print(f"Decifratura e analisi formule per il foglio: {sheet_name}...")
    raw_bytes = get_decrypted_bytes(file_path)
    wb_val = openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=True)
    wb_form = openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=False)

    target_name = None
    for name in wb_val.sheetnames:
        if name.lower().strip() == sheet_name.lower().strip():
            target_name = name
            break

    if not target_name:
        print(f"Errore: Foglio '{sheet_name}' non trovato nella cartella. Fogli disponibili: {wb_val.sheetnames}")
        return

    s_val = wb_val[target_name]
    s_form = wb_form[target_name]

    print("\n" + "=" * 115)
    print(f"                  ISPEZIONE FORMULE E VALORI EXCEL: FOGLIO '{target_name}'")
    print("=" * 115)
    
    # 1. Riepilogo Dashboard (Celle colonna K)
    print("\n--- CELLE DI RIEPILOGO GENERALE (Colonna K) ---")
    print(f"{'Cella':<8} | {'Valore Valutato':<22} | {'Formula Grezza'}")
    print("-" * 75)
    for r in [3, 5, 9, 11, 15, 17, 21, 23, 27, 29, 33, 35]:
        v = s_val.cell(row=r, column=11).value
        f = s_form.cell(row=r, column=11).value
        if v is not None or f is not None:
            print(f"K{r:<6} | {str(v):<22} | {str(f)}")

    # 2. Sezione Crediti (da riga 43 a riga 65)
    print("\n--- SEZIONE CREDITI (Righe 43 a 65) ---")
    print(f"{'Riga':<6} | {'Col A (Etichetta)':<20} | {'Col B (Prezzo / Formula)':<40} | {'Col C (Oggetto)':<22} | {'Col D (Verso)'}")
    print("-" * 115)
    for r in range(43, 66):
        a_val = str(s_val.cell(row=r, column=1).value or '')
        b_val = str(s_val.cell(row=r, column=2).value or '')
        b_form = str(s_form.cell(row=r, column=2).value or '')
        c_val = str(s_val.cell(row=r, column=3).value or '')
        d_val = str(s_val.cell(row=r, column=4).value or '')

        if any([a_val, b_val, c_val, d_val, b_form]):
            b_display = b_form if b_form != b_val else b_val
            if b_form.startswith("="):
                b_display = f"{b_val} [{b_form}]"
            print(f"R{r:02d}   | {a_val:<20} | {b_display:<40} | {c_val:<22} | {d_val}")

    # 3. Controllo incrociato con il foglio Dashboard se presente
    if "Dashboard" in wb_val.sheetnames:
        print("\n--- RIGHE CORRISPONDENTI NEL FOGLIO 'Dashboard' ---")
        dash_val = wb_val["Dashboard"]
        dash_form = wb_form["Dashboard"]
        for r in range(1, 15):
            m_label = str(dash_val.cell(row=r, column=1).value or '')
            if target_name.lower() in m_label.lower():
                cred_val = dash_val.cell(row=r, column=5).value
                cred_form = dash_form.cell(row=r, column=5).value
                print(f"Dashboard Riga {r} ({m_label}): Colonna Crediti = {cred_val} [Formula: {cred_form}]")

    print("=" * 115 + "\n")
    wb_val.close()
    wb_form.close()


def migrate_workbook(
    file_path: Path,
    year: int,
    dry_run: bool = False,
    allow_mismatches: bool = False,
    debug_month: Optional[str] = None,
) -> bool:
    """
    Esegue la scansione di tutti i fogli mensili di una cartella di lavoro Excel,
    effettua la verifica di quadratura e carica i dati nel database SQLite.
    """
    if not file_path.exists():
        print(f"Errore: Il file {file_path} non esiste.")
        return False

    db.init_db()
    categories_map = db.get_categories_map()
    default_account_id = db.get_default_account_id()

    print(f"Apertura del file: {file_path.name} (Anno: {year})")
    try:
        wb = open_workbook_securely(file_path)
    except Exception as e:
        print(f"Impossibile aprire il file Excel: {e}")
        return False

    all_records = []
    mismatches = []

    print("\n" + "=" * 95)
    print(f"{'Mese':<12} | {'Sezione':<14} | {'Totale Excel (€)':<18} | {'Totale Letto (€)':<18} | {'Delta (€)':<12} | {'Esito'}")
    print("-" * 95)

    for sheet_name in wb.sheetnames:
        if sheet_name.lower().strip() not in MONTH_MAP:
            continue

        sheet = wb[sheet_name]
        is_debug = bool(debug_month and sheet_name.lower().strip() == debug_month.lower().strip())
        records, audit = extract_sheet_data(
            sheet=sheet,
            sheet_name=sheet_name,
            file_name=file_path.name,
            year=year,
            categories_map=categories_map,
            default_account_id=default_account_id,
            debug=is_debug,
        )
        all_records.extend(records)

        for sezione, audit_data in audit.items():
            tot_excel, tot_letto = audit_data[0], audit_data[1]
            note = audit_data[2] if len(audit_data) > 2 else ""
            delta = tot_letto - tot_excel
            # Tolleranza standard di 1 centesimo per arrotondamenti floating point di Excel
            esito = "MATCH" if abs(delta) <= Decimal("0.01") else "MISMATCH"
            if esito == "MISMATCH":
                mismatches.append({
                    "mese": sheet_name,
                    "sezione": sezione,
                    "tot_excel": tot_excel,
                    "tot_letto": tot_letto,
                    "delta": delta,
                    "note": note,
                })
            print(f"{sheet_name:<12} | {sezione:<14} | {tot_excel:>18.2f} | {tot_letto:>18.2f} | {delta:>12.2f} | {esito}")

    wb.close()
    print("=" * 95)

    print(f"\nTotale transazioni valide estratte: {len(all_records)}")

    if mismatches:
        print("\n" + "=" * 115)
        print("                                RIEPILOGO DISCREPANZE RILEVATE (AUDIT)")
        print("=" * 115)
        print(f"{'Mese':<12} | {'Sezione':<14} | {'Totale Excel (€)':<18} | {'Totale Letto (€)':<18} | {'Delta (€)':<12} | {'Dettaglio'}")
        print("-" * 115)
        for m in mismatches:
            print(f"{m['mese']:<12} | {m['sezione']:<14} | {m['tot_excel']:>18.2f} | {m['tot_letto']:>18.2f} | {m['delta']:>12.2f} | {m['note']}")
        print("=" * 115)

    if mismatches and not allow_mismatches:
        print("\nATTENZIONE: Rilevate discrepanze di quadratura tra i totali calcolati da Excel e le righe lette.")
        print("La procedura transazionale si arresta per preservare la consistenza contabile.")
        print(f"Per autorizzare la migrazione delle {len(all_records)} transazioni estratte ignorando i delta delle formule Excel:")
        print("    Aggiungi il flag: --allow-mismatches")
        return False

    if mismatches and allow_mismatches:
        print("\n[AVVISO]: Flag --allow-mismatches attivo. Procedura forzata nonostante i delta di quadratura.")

    zero_records = [r for r in all_records if r["importo"] == 0]
    if zero_records:
        print(f"\n[ERRORE]: Trovate {len(zero_records)} transazioni con importo nullo (0.00 €):")
        for z in zero_records:
            print(f"  {z['data']} | {z['tipologia']} | {z['descrizione']}")
        return False

    neg_records = [r for r in all_records if r["importo"] < 0]
    if neg_records:
        print(f"\nRilevate {len(neg_records)} transazioni con importo negativo (resi o storni contabili registrati):")
        for n in neg_records:
            print(f"  {n['data']} | {n['tipologia']} | {n['importo']:>8.2f} € | {n['descrizione']}")

    if dry_run:
        print("\n[MODALITA' DRY-RUN]: Nessuna modifica scritta su database.")
        return True

    print("\nScrittura transazionale nel database SQLite...")
    inserted_count = 0
    try:
        with db.transaction() as cur:
            for rec in all_records:
                cur.execute(
                    """
                    INSERT INTO transazioni (
                        data, tipologia, importo, conto_id, categoria_id,
                        controparte, credito_origine_id, descrizione, source_hash
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (source_hash) DO NOTHING
                    """,
                    (
                        rec["data"],
                        rec["tipologia"],
                        rec["importo"],
                        rec["conto_id"],
                        rec["categoria_id"],
                        rec["controparte"],
                        rec["credito_origine_id"],
                        rec["descrizione"],
                        rec["source_hash"],
                    ),
                )
                inserted_count += cur.rowcount
    except sqlite3.IntegrityError as e:
        print(f"\n[ERRORE VINCOLO INTEGRITA']: {e}")
        print("Dettaglio del record che ha causato la violazione:")
        print(f"  {rec}")
        return False

    print(f"Migrazione completata con successo: {inserted_count} record inseriti ({len(all_records) - inserted_count} duplicati ignorati).")
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Migrazione deterministica da file Excel a SQLite.")
    parser.add_argument(
        "--file",
        type=str,
        default=str(EXCEL_TEMPLATE_PATH) if EXCEL_TEMPLATE_PATH else None,
        help="Percorso del file Excel (obbligatorio se FINANCE_EXCEL_TEMPLATE_PATH non è impostata)",
    )
    parser.add_argument("--year", type=int, default=datetime.now().year, help="Anno di riferimento dei dati")
    parser.add_argument("--dry-run", action="store_true", help="Esegue solo il parsing e l'audit senza scrivere nel DB")
    parser.add_argument("--allow-mismatches", action="store_true", help="Consente la migrazione anche in presenza di discrepanze nelle formule Excel")
    parser.add_argument("--debug-month", type=str, help="Stampa l'ispezione analitica riga per riga del mese specificato (es. 'Gennaio')")
    
    parser.add_argument("--inspect-formulas", type=str, help="Mostra l'analisi incrociata tra formule grezze e valori valutati per un foglio (es. 'Gennaio')")
    
    args = parser.parse_args()
    if not args.file:
        parser.error("Specificare --file oppure impostare FINANCE_EXCEL_TEMPLATE_PATH.")

    if args.inspect_formulas:
        inspect_formulas(Path(args.file), args.inspect_formulas)
    else:
        migrate_workbook(
            Path(args.file),
            args.year,
            dry_run=args.dry_run,
            allow_mismatches=args.allow_mismatches,
            debug_month=args.debug_month,
        )
