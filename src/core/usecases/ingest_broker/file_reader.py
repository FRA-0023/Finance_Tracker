"""
Lettura unificata dei file degli intermediari (Excel con intestazione a riga 6, CSV con delimitatore automatico).
"""

import csv
import io
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import pandas as pd

from src.core.usecases.ingest_broker.value_parsing import parse_decimal

TabularData = Tuple[List[str], List[Dict[str, Any]]]


def extract_fineco_movements_from_excel(
    excel_source: Union[Path, io.BytesIO],
) -> Optional[Dict[str, Any]]:
    """
    Riconosce ed estrae i movimenti e i metadati di testata dal tracciato Fineco Conto Corrente (movements_*.xlsx).
    Restituisce None se il foglio non corrisponde al formato Fineco Conto Corrente.
    """
    if isinstance(excel_source, io.BytesIO):
        excel_source.seek(0)
    df_raw = pd.read_excel(excel_source, header=None, engine="openpyxl")
    if df_raw.empty:
        return None

    header_idx = None
    for idx in range(min(25, len(df_raw))):
        row_vals = [str(x).strip().lower() for x in df_raw.iloc[idx] if pd.notna(x)]
        if ("data_operazione" in row_vals or "data" in row_vals) and "descrizione_completa" in row_vals:
            header_idx = idx
            break

    if header_idx is None:
        return None

    conto_num = None
    valuta_conto = "EUR"
    saldo_finale = None
    periodo_al = None
    for idx in range(header_idx):
        first_cell = str(df_raw.iloc[idx, 0]).strip() if pd.notna(df_raw.iloc[idx, 0]) else ""
        if first_cell.lower().startswith("conto corrente:"):
            conto_num = first_cell.split(":", 1)[1].strip()
            m_ccy = re.match(r"^([A-Z]{3})\d+", conto_num.upper())
            if m_ccy:
                valuta_conto = m_ccy.group(1)
        elif first_cell.lower().startswith("saldo finale:"):
            saldo_finale = parse_decimal(first_cell.split(":", 1)[1].strip())
        elif "al:" in first_cell.lower():
            m_al = re.search(r"al:\s*(\d{2}/\d{2}/\d{4})", first_cell, re.IGNORECASE)
            if m_al:
                periodo_al = m_al.group(1)

    headers = [str(col).strip() if pd.notna(col) else f"col_{c_idx}" for c_idx, col in enumerate(df_raw.iloc[header_idx])]
    df_data = df_raw.iloc[header_idx + 1 :].copy()
    df_data.columns = headers
    df_clean = df_data.dropna(how="all")
    return {
        "conto_numero": conto_num,
        "valuta_conto": valuta_conto,
        "saldo_finale": saldo_finale,
        "periodo_al": periodo_al,
        "headers": headers,
        "records": df_clean.to_dict(orient="records"),
    }


def extract_records_from_excel(excel_source: Union[Path, io.BytesIO]) -> TabularData:
    # Carica il foglio senza header predefinito per localizzare la riga dei titoli con tolleranza
    df_raw = pd.read_excel(excel_source, header=None, engine="openpyxl")
    if df_raw.empty:
        return [], []

    header_idx = None
    # Scansiona le prime 15 righe per individuare la riga con le intestazioni delle colonne
    for idx in range(min(15, len(df_raw))):
        row_vals = [str(x).strip().lower() for x in df_raw.iloc[idx] if pd.notna(x)]
        if any("data valuta" in x or "operazione" in x for x in row_vals) and any("isin" in x or "titolo" in x for x in row_vals):
            header_idx = idx
            break

    # Se non rilevata per via di variazioni lessicali, utilizziamo la riga 6 (indice 5) come da specifica
    if header_idx is None:
        header_idx = 5 if len(df_raw) > 5 else 0

    headers = [str(col).strip() if pd.notna(col) else f"col_{c_idx}" for c_idx, col in enumerate(df_raw.iloc[header_idx])]

    # I valori partono dalla riga 8 (indice header_idx + 2 se presente riga vuota/separatore alla 7)
    data_start_idx = header_idx + 2 if (header_idx + 2) < len(df_raw) else header_idx + 1
    df_data = df_raw.iloc[data_start_idx:].copy()
    df_data.columns = headers

    # Scarta righe completamente vuote
    df_clean = df_data.dropna(how="all")
    records = df_clean.to_dict(orient="records")
    return headers, records


def read_tabular_source(
    file_source: Union[str, Path, io.StringIO, io.BytesIO],
) -> Tuple[Optional[TabularData], Optional[str]]:
    """
    Restituisce ((intestazioni, righe), None) in caso di successo oppure (None, messaggio_errore).
    """
    is_excel = False
    excel_source: Union[Path, io.BytesIO, None] = None
    raw_text = None

    if isinstance(file_source, (str, Path)):
        path = Path(file_source)
        if not path.exists():
            return None, f"File non trovato: {path}"
        if path.suffix.lower() in [".xlsx", ".xls"]:
            is_excel = True
            excel_source = path
        else:
            raw_text = path.read_text(encoding="utf-8-sig", errors="replace")
    elif isinstance(file_source, io.BytesIO):
        file_source.seek(0)
        prefix = file_source.read(8)
        file_source.seek(0)
        if prefix.startswith(b"PK") or prefix.startswith(b"\xd0\xcf\x11\xe0"):
            is_excel = True
            excel_source = file_source
        else:
            raw_text = file_source.getvalue().decode("utf-8-sig", errors="replace")
    elif isinstance(file_source, io.StringIO):
        raw_text = file_source.getvalue()
    else:
        return None, "Tipo di sorgente file non supportato."

    if is_excel and excel_source is not None:
        try:
            return extract_records_from_excel(excel_source), None
        except Exception as e:
            return None, f"Errore durante l'apertura del file Excel: {e}"

    first_line = raw_text.splitlines()[0] if raw_text and raw_text.splitlines() else ""
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    reader = csv.DictReader(io.StringIO(raw_text or ""), delimiter=delimiter)
    fields = [f.strip() for f in reader.fieldnames if f] if reader.fieldnames else []
    return (fields, list(reader)), None
