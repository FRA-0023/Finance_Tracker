"""
Estrazione dati dalle viste SQLite e calcolo degli indicatori chiave (KPI) per il reporting.
"""

from pathlib import Path
import sqlite3
from typing import Any, Dict

import pandas as pd

from config import DATABASE_PATH


def load_report_data(db_path: Path = DATABASE_PATH) -> Dict[str, Any]:
    """
    Estrae le serie temporali e le aggregazioni native dalle viste analitiche del database.
    """
    conn = sqlite3.connect(str(db_path))
    try:
        # 1. Curva patrimoniale progressiva
        df_patrimonio = pd.read_sql_query(
            "SELECT data, variazione, saldo_progressivo FROM v_andamento_patrimoniale ORDER BY data ASC, transazione_id ASC;",
            conn,
        )

        # 2. Aggregazione mensile per tipologia
        df_mensile = pd.read_sql_query(
            "SELECT periodo, tipologia, numero_transazioni, totale_importo FROM v_aggregazione_mensile_tipologia ORDER BY periodo ASC;",
            conn,
        )

        # 3. Spese per categoria e macrocategoria
        df_categorie = pd.read_sql_query(
            "SELECT periodo, macrocategoria, categoria, totale_speso, percentuale_su_spese_mese FROM v_spese_mensili_categoria ORDER BY periodo DESC;",
            conn,
        )

        # 4. Stato crediti verso terzi
        df_crediti = pd.read_sql_query(
            "SELECT credito_id, data_erogazione, controparte, importo_erogato, totale_rimborsato, debito_residuo, stato_credito, ultima_data_rimborso, descrizione FROM v_stato_crediti;",
            conn,
        )

        # 5. Riepilogo annuale consolidato
        df_annuale = pd.read_sql_query(
            """
            SELECT 
                substr(data, 1, 4) AS anno,
                COUNT(*) AS totale_transazioni,
                ROUND(SUM(CASE WHEN tipologia IN ('entrata', 'rimborso_credito') THEN importo ELSE 0 END), 2) AS entrate,
                ROUND(SUM(CASE WHEN tipologia IN ('spesa', 'beneficienza') THEN importo ELSE 0 END), 2) AS uscite,
                ROUND(SUM(CASE WHEN tipologia = 'investimento' THEN importo ELSE 0 END), 2) AS investimenti,
                ROUND(SUM(CASE WHEN tipologia = 'credito' THEN importo WHEN tipologia = 'rimborso_credito' THEN -importo ELSE 0 END), 2) AS crediti_netti
            FROM transazioni
            GROUP BY anno
            ORDER BY anno ASC;
            """,
            conn,
        )

        # Consolidamento acquisti broker nel riepilogo annuale e mensile
        df_broker_ann = pd.read_sql_query(
            "SELECT substr(data, 1, 4) AS anno, ROUND(SUM(totale), 2) AS broker_inv FROM operazioni_investimenti WHERE tipo_operazione = 'acquisto' GROUP BY anno;",
            conn,
        )
        if not df_broker_ann.empty:
            df_annuale = pd.merge(df_annuale, df_broker_ann, on="anno", how="left")
            df_annuale["broker_inv"] = df_annuale["broker_inv"].fillna(0.0)
            df_annuale["investimenti"] = (df_annuale["investimenti"] + df_annuale["broker_inv"]).round(2)
            df_annuale.drop(columns=["broker_inv"], inplace=True)

        df_broker_m = pd.read_sql_query(
            "SELECT substr(data, 1, 7) AS periodo, COUNT(*) AS numero_transazioni, ROUND(SUM(totale), 2) AS totale_importo FROM operazioni_investimenti WHERE tipo_operazione = 'acquisto' GROUP BY periodo;",
            conn,
        )
        if not df_broker_m.empty:
            df_broker_m["tipologia"] = "investimento"
            df_mensile = pd.concat([df_mensile, df_broker_m[["periodo", "tipologia", "numero_transazioni", "totale_importo"]]], ignore_index=True)
            df_mensile = (
                df_mensile.groupby(["periodo", "tipologia"], as_index=False)
                .agg({"numero_transazioni": "sum", "totale_importo": "sum"})
                .sort_values("periodo")
                .reset_index(drop=True)
            )
            df_mensile["totale_importo"] = df_mensile["totale_importo"].round(2)

        # 6. Top 10 spese maggiori
        df_top_spese = pd.read_sql_query(
            """
            SELECT t.data, c.nome AS categoria, c.macrocategoria, t.importo, t.descrizione
            FROM transazioni t
            JOIN categorie c ON t.categoria_id = c.id
            WHERE t.tipologia = 'spesa'
            ORDER BY t.importo DESC
            LIMIT 10;
            """,
            conn,
        )
    finally:
        conn.close()

    return {
        "patrimonio": df_patrimonio,
        "mensile": df_mensile,
        "categorie": df_categorie,
        "crediti": df_crediti,
        "annuale": df_annuale,
        "top_spese": df_top_spese,
    }


def compute_kpis(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Calcola gli indicatori chiave di prestazione (KPI) per l'header del report.
    """
    df_pat = data["patrimonio"]
    df_ann = data["annuale"]
    df_cred = data["crediti"]

    saldo_attuale = float(df_pat["saldo_progressivo"].iloc[-1]) if not df_pat.empty else 0.00
    tot_entrate = float(df_ann["entrate"].sum()) if not df_ann.empty else 0.00
    tot_uscite = float(df_ann["uscite"].sum()) if not df_ann.empty else 0.00
    tot_investito = float(df_ann["investimenti"].sum()) if not df_ann.empty else 0.00
    crediti_aperti = float(df_cred["debito_residuo"].sum()) if not df_cred.empty else 0.00

    margine_netto = tot_entrate - tot_uscite
    savings_rate = (margine_netto / tot_entrate * 100.0) if tot_entrate > 0 else 0.0
    flusso_netto = margine_netto - tot_investito

    return {
        "saldo_attuale": saldo_attuale,
        "tot_entrate": tot_entrate,
        "tot_uscite": tot_uscite,
        "tot_investito": tot_investito,
        "crediti_aperti": crediti_aperti,
        "savings_rate": savings_rate,
        "margine_netto": margine_netto,
        "flusso_netto": flusso_netto,
    }
