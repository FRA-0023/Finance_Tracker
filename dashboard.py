"""
Dashboard interattiva locale per Finance Tracker realizzata con Streamlit.
Orchestratore principale dell'interfaccia utente: gestisce l'autenticazione tramite master passphrase,
il ciclo di vita del server locale, la barra laterale dei filtri globali e delega il rendering alle schede modulari.
"""

import os
from pathlib import Path
import sqlite3
import threading
import time

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from backup import verify_master_passphrase
from config import DATABASE_PATH
from db import get_connection
from src.container import default_container
from src.core.usecases.backup_database_usecase import DEFAULT_CRED_TARGET
from src.ui.theme import (
    BG_CARD,
    BG_CARD_SUBTLE,
    BORDER_COLOR,
    COLOR_PRIMARY,
    COLOR_SUCCESS,
    TEXT_COLOR,
    TEXT_MUTED,
    TEXT_SUBTLE,
    format_currency,
    inject_global_css as _theme_inject_global_css,
    is_privacy_mode,
)
from src.ui.tabs.overview_tab import render_overview_tab
from src.ui.tabs.income_tab import render_income_tab
from src.ui.dialogs.new_transaction_dialog import open_new_transaction_dialog
from src.ui.dialogs.edit_transaction_dialog import open_edit_transaction_dialog
from src.ui.dialogs.edit_liquidity_dialog import open_edit_liquidity_dialog
from src.ui.tabs.investments import render_investments_tab
from src.ui.tabs.expenses_tab import render_expenses_tab
from src.ui.tabs.credits_tab import render_credits_tab
from src.core.usecases.credit_status import compute_credit_status
from src.ui.tabs.analytics_tab import render_analytics_tab
from src.ui.tabs.transactions_tab import render_transactions_tab

_AUTO_SHUTDOWN_STARTED = False


def _browser_session_watchdog(initial_grace_seconds: int = 600, idle_seconds: int = 120):
    """
    Monitora le sessioni WebSocket attive del browser.
    Quando la finestra del browser viene chiusa, termina il processo Streamlit in background.
    """
    # Finestra di grazia iniziale per consentire il primo avvio del browser tramite launcher .vbs senza terminare subito
    time.sleep(initial_grace_seconds)
    consecutive_zero = 0

    while True:
        time.sleep(1)
        try:
            from streamlit.runtime import Runtime
            rt = Runtime.instance()
            if rt and hasattr(rt, "_session_mgr") and rt._session_mgr:
                active_count = rt._session_mgr.num_active_sessions()
                if active_count == 0:
                    consecutive_zero += 1
                    if consecutive_zero >= idle_seconds:
                        os._exit(0)
                else:
                    consecutive_zero = 0
        except Exception:
            pass


def start_auto_shutdown_watchdog():
    global _AUTO_SHUTDOWN_STARTED
    if not _AUTO_SHUTDOWN_STARTED:
        _AUTO_SHUTDOWN_STARTED = True
        t = threading.Thread(target=_browser_session_watchdog, daemon=True)
        t.start()


# Chiamato prima di qualsiasi output Streamlit per rispettare il vincolo di layout di st.set_page_config
st.set_page_config(
    page_title="Finance Tracker OS",
    page_icon="◈",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _vault_emblem_svg(size: int = 24) -> str:
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        f'xmlns="http://www.w3.org/2000/svg" style="flex-shrink:0;">'
        f'<rect x="2" y="3" width="20" height="18" rx="4" fill="rgba(59,130,246,0.12)" stroke="#3b82f6" stroke-width="1.6"/>'
        f'<path d="M7 15L10.5 11.2L13.5 13.8L17.5 9" stroke="#10b981" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'
        f'<circle cx="17.5" cy="9" r="1.4" fill="#10b981"/>'
        f'</svg>'
    )


def _check_database_ready(db_path: Path) -> tuple[bool, str]:
    """Verifica esistenza fisica e schema minimo del database senza creare file vuoti su disco."""
    target = Path(db_path)
    if not target.exists():
        return False, "missing_file"

    required_tables = {
        "transazioni",
        "conti",
        "categorie",
        "saldi_patrimonio_annuali",
        "operazioni_investimenti",
    }
    try:
        # Modalità read-only via URI per evitare che sqlite3.connect crei un file .db vuoto prima dell'onboarding
        conn = sqlite3.connect(f"{target.resolve().as_uri()}?mode=ro", uri=True)
        try:
            rows = conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'view');").fetchall()
            present = {r[0] for r in rows}
        finally:
            conn.close()
    except sqlite3.Error:
        return False, "unreadable"

    if not required_tables.issubset(present):
        return False, "missing_schema"
    return True, "ok"


def _render_empty_db_onboarding(db_path: Path, reason: str) -> None:
    """Mostra un pannello guidato di bootstrap quando il database locale o lo schema non sono presenti."""
    status_title = (
        "Database locale non rilevato"
        if reason == "missing_file"
        else "Schema relazionale non inizializzato"
    )
    mode_badge = "DEV SANDBOX" if os.environ.get("FINANCE_TRACKER_DEV_MODE") == "1" else "PRODUCTION LEDGER"

    _, col_center, _ = st.columns([0.8, 2.4, 0.8])
    with col_center:
        st.markdown(
            f"""
            <div style="margin-top: 48px; padding: 28px 30px; background: linear-gradient(180deg, {BG_CARD_SUBTLE} 0%, {BG_CARD} 100%); border: 1px solid {BORDER_COLOR}; border-radius: 14px; box-shadow: 0 18px 48px rgba(0,0,0,0.45);">
                <div style="display:flex; align-items:center; justify-content:space-between; gap:12px; margin-bottom:14px;">
                    <div style="display:flex; align-items:center; gap:10px;">
                        {_vault_emblem_svg(26)}
                        <div>
                            <div style="font-size:18px; font-weight:700; color:{TEXT_COLOR}; letter-spacing:-0.02em;">{status_title}</div>
                            <div style="font-size:12px; color:{TEXT_SUBTLE};">Target configurato: <code style="color:#93c5fd;">{db_path.name}</code></div>
                        </div>
                    </div>
                    <span class="ft-mono" style="font-size:10.5px; font-weight:600; color:#f59e0b; background:rgba(245,158,11,0.12); border:1px solid rgba(245,158,11,0.28); padding:3px 9px; border-radius:9999px;">
                        {mode_badge}
                    </span>
                </div>
                <p style="color:{TEXT_MUTED}; font-size:13.5px; line-height:1.55; margin-bottom:18px;">
                    Inizializza un database SQLite WAL prima di aprire le viste analitiche. Per valutare la dashboard con dati sintetici realistici, genera il database demo dedicato.
                </p>
                <div style="display:grid; grid-template-columns:1fr; gap:12px;">
                    <div style="background:{BG_CARD}; border:1px solid {BORDER_COLOR}; border-left:3px solid {COLOR_PRIMARY}; border-radius:9px; padding:14px 16px;">
                        <div style="font-size:12px; font-weight:700; text-transform:uppercase; letter-spacing:0.05em; color:#93c5fd; margin-bottom:6px;">
                            Opzione 1 · Sandbox Demo (Dati Sintetici)
                        </div>
                        <div style="font-size:12.5px; color:{TEXT_SUBTLE}; margin-bottom:8px;">
                            Popola <code>dev_mock.db</code> con movimenti, portafoglio ETF, crediti e ricorrenze fittizie, poi avvia in modalita demo:
                        </div>
                        <pre style="margin:0; padding:10px 12px; background:#090b10; border:1px solid {BORDER_COLOR}; border-radius:7px; font-size:12px; color:#e2e8f0; overflow-x:auto;">python generate_dev_mock_db.py
$env:FINANCE_TRACKER_DEV_MODE="1"; streamlit run dashboard.py</pre>
                    </div>
                    <div style="background:{BG_CARD}; border:1px solid {BORDER_COLOR}; border-left:3px solid {COLOR_SUCCESS}; border-radius:9px; padding:14px 16px;">
                        <div style="font-size:12px; font-weight:700; text-transform:uppercase; letter-spacing:0.05em; color:#34d399; margin-bottom:6px;">
                            Opzione 2 · Ledger Vuoto di Produzione
                        </div>
                        <div style="font-size:12.5px; color:{TEXT_SUBTLE}; margin-bottom:8px;">
                            Crea lo schema relazionale pulito su <code>finance.db</code> pronto per inserimenti CLI o importazione fogli:
                        </div>
                        <pre style="margin:0; padding:10px 12px; background:#090b10; border:1px solid {BORDER_COLOR}; border-radius:7px; font-size:12px; color:#e2e8f0; overflow-x:auto;">python -c "import db; db.init_db()"
streamlit run dashboard.py</pre>
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def authenticate():
    """
    Blocca la visualizzazione dei dati fino all'inserimento della corretta master passphrase.
    """
    if st.session_state.get("authenticated", False):
        return True

    has_vault_key = default_container.vault_adapter.get_secret(DEFAULT_CRED_TARGET) is not None

    _, col_center, _ = st.columns([1.05, 1.5, 1.05])
    with col_center:
        st.markdown(
            f"""
            <div style="margin-top: 72px; margin-bottom: 14px; padding: 26px 26px 22px 26px; background: linear-gradient(180deg, {BG_CARD_SUBTLE} 0%, {BG_CARD} 100%); border: 1px solid {BORDER_COLOR}; border-radius: 14px; box-shadow: 0 20px 50px rgba(0, 0, 0, 0.55);">
                <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 14px;">
                    <div style="display: flex; align-items: center; gap: 11px;">
                        {_vault_emblem_svg(28)}
                        <div>
                            <div style="font-size: 19px; font-weight: 700; color: {TEXT_COLOR}; letter-spacing: -0.025em; line-height: 1.2;">Finance Tracker OS</div>
                            <div style="font-size: 11.5px; color: {TEXT_SUBTLE}; margin-top: 2px;">Local-First Relational Accounting</div>
                        </div>
                    </div>
                    <span class="ft-mono" style="font-size: 10px; font-weight: 600; color: #34d399; background: rgba(16, 185, 129, 0.10); border: 1px solid rgba(16, 185, 129, 0.25); padding: 3px 8px; border-radius: 9999px; letter-spacing: 0.04em;">
                        VAULT GATE
                    </span>
                </div>
                <p style="color: {TEXT_MUTED}; font-size: 13px; line-height: 1.5; margin: 0 0 12px 0;">
                    Inserisci la Master Passphrase custodita nel Vault di sistema per sbloccare la sessione contabile locale.
                </p>
                <div style="display: flex; gap: 8px; flex-wrap: wrap;">
                    <span class="ft-mono" style="font-size: 10.5px; color: {TEXT_SUBTLE}; background: rgba(255,255,255,0.03); border: 1px solid {BORDER_COLOR}; padding: 2px 8px; border-radius: 5px;">SQLite WAL</span>
                    <span class="ft-mono" style="font-size: 10.5px; color: {TEXT_SUBTLE}; background: rgba(255,255,255,0.03); border: 1px solid {BORDER_COLOR}; padding: 2px 8px; border-radius: 5px;">AES-256-GCM</span>
                    <span class="ft-mono" style="font-size: 10.5px; color: {TEXT_SUBTLE}; background: rgba(255,255,255,0.03); border: 1px solid {BORDER_COLOR}; padding: 2px 8px; border-radius: 5px;">Zero Telemetry</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        with st.form("login_form"):
            entered_password = st.text_input(
                "Master Passphrase",
                type="password",
                placeholder="Inserisci Master Passphrase...",
                label_visibility="collapsed",
            )
            submitted = st.form_submit_button("Sblocca Archivio Sicuro", use_container_width=True, type="primary")

            if submitted:
                if verify_master_passphrase(entered_password):
                    st.session_state["authenticated"] = True
                    st.rerun()
                else:
                    st.error("Passphrase non corretta o chiave assente nel Vault di sistema.")

        if not has_vault_key:
            st.caption("Nessuna passphrase registrata nel Credential Vault. Configura la chiave iniziale con `python backup.py --store-key`.")

    return False


@st.cache_data(ttl=60)
def load_all_data():
    """
    Carica i dati dal database SQLite locale applicando caching per reattività immediata.
    """
    conn = get_connection(DATABASE_PATH)
    try:
        df_tx = pd.read_sql_query(
            """
            SELECT 
                t.id, t.data, t.tipologia, t.importo, c.nome AS conto,
                cat.nome AS categoria, cat.macrocategoria,
                t.controparte, t.credito_origine_id, t.descrizione, t.source_hash
            FROM transazioni t
            JOIN conti c ON t.conto_id = c.id
            LEFT JOIN categorie cat ON t.categoria_id = cat.id
            ORDER BY t.data DESC, t.id DESC;
            """,
            conn,
        )

        df_pat = pd.read_sql_query(
            "SELECT data, variazione, saldo_progressivo FROM v_andamento_patrimoniale ORDER BY data ASC, transazione_id ASC;",
            conn,
        )

        # Lo stato per singolo credito deriva dal ledger con FIFO cronologico, non dalla vista SQL aggregata per persona
        df_cred = compute_credit_status(df_tx)

        df_saldi_pat = pd.read_sql_query(
            "SELECT anno, sezione, voce, importo, data_rilevazione FROM saldi_patrimonio_annuali ORDER BY anno DESC, importo DESC;",
            conn,
        )

        df_op_inv = pd.read_sql_query(
            "SELECT id, transazione_id, strumento_id, data, tipo_operazione, quote, prezzo_unitario, commissioni, totale FROM operazioni_investimenti;",
            conn,
        )
    finally:
        conn.close()
    return df_tx, df_pat, df_cred, df_saldi_pat, df_op_inv


@st.cache_data(ttl=60)
def load_portfolio_summary_value() -> float:
    """Memorizza in cache il controvalore live del portafoglio evitando query ad ogni rerun."""
    try:
        summ = default_container.portfolio_repo.get_portfolio_summary()
        return float(sum(p["valore_mercato"] for p in summ if "valore_mercato" in p))
    except Exception:
        return 0.0


def compute_monthly_liquidity_balance(
    df_tx: pd.DataFrame,
    df_saldi_pat: pd.DataFrame,
    df_pat_view: pd.DataFrame,
    df_pat_all: pd.DataFrame,
    anno_sel: str,
    mese_sel: str,
) -> tuple[float, float | None, pd.DataFrame]:
    """
    Calcola dinamicamente il saldo di liquidita al termine del mese selezionato,
    ancorandosi agli snapshot patrimoniali di saldi_patrimonio_annuali e ai flussi netti di cassa.
    """
    mese_key = f"{anno_sel}-{mese_sel}"
    fine_mese = f"{mese_key}-31"
    anno_int = int(anno_sel)

    def _net_cash_flow(df_sub: pd.DataFrame) -> float:
        if df_sub.empty:
            return 0.0
        inflows = float(df_sub[df_sub["tipologia"].isin(["entrata", "rimborso_credito"])]["importo"].sum())
        outflows = float(
            df_sub[df_sub["tipologia"].isin(["spesa", "beneficienza", "investimento", "credito"])]["importo"].sum()
        )
        return inflows - outflows

    df_tx_year = df_tx[df_tx["data"].str.slice(0, 4) == str(anno_sel)] if not df_tx.empty else pd.DataFrame()
    df_tx_month = df_tx[df_tx["data"].str.slice(0, 7) == mese_key] if not df_tx.empty else pd.DataFrame()
    month_delta = _net_cash_flow(df_tx_month) if not df_tx_month.empty else None

    snap_curr = (
        df_saldi_pat[(df_saldi_pat["anno"] == anno_int) & (df_saldi_pat["sezione"] == "disponibilita_liquide")]
        if df_saldi_pat is not None and not df_saldi_pat.empty
        else pd.DataFrame()
    )
    snap_prev = (
        df_saldi_pat[(df_saldi_pat["anno"] == anno_int - 1) & (df_saldi_pat["sezione"] == "disponibilita_liquide")]
        if df_saldi_pat is not None and not df_saldi_pat.empty
        else pd.DataFrame()
    )

    if not snap_curr.empty:
        # Ancora all'indietro rispetto allo snapshot certificato dell'esercizio sottraendo i flussi successivi al mese
        base_curr = float(snap_curr["importo"].sum())
        df_after = df_tx_year[df_tx_year["data"] > fine_mese] if not df_tx_year.empty else pd.DataFrame()
        saldo_mese = base_curr - _net_cash_flow(df_after)
    elif not snap_prev.empty:
        # Esercizio privo di snapshot proprio: somma i flussi YTD al saldo di chiusura dell'anno precedente
        base_prev = float(snap_prev["importo"].sum())
        df_ytd = df_tx_year[df_tx_year["data"] <= fine_mese] if not df_tx_year.empty else pd.DataFrame()
        saldo_mese = base_prev + _net_cash_flow(df_ytd)
    elif not df_pat_view.empty:
        saldo_mese = float(df_pat_view["saldo_progressivo"].iloc[-1])
        month_delta = float(df_pat_view["saldo_progressivo"].iloc[-1] - df_pat_view["saldo_progressivo"].iloc[0])
    else:
        df_pat_prior = df_pat_all[df_pat_all["data"] < f"{mese_key}-01"] if not df_pat_all.empty else pd.DataFrame()
        saldo_mese = float(df_pat_prior["saldo_progressivo"].iloc[-1]) if not df_pat_prior.empty else 0.0

    # Allinea la curva visiva mensile al saldo ancorato mantenendo la pendenza giornaliera reale
    df_pat_aligned = df_pat_view.copy()
    if not df_pat_aligned.empty:
        offset = saldo_mese - float(df_pat_aligned["saldo_progressivo"].iloc[-1])
        df_pat_aligned["saldo_progressivo"] = (df_pat_aligned["saldo_progressivo"] + offset).round(2)

    return round(saldo_mese, 2), (round(month_delta, 2) if month_delta is not None else None), df_pat_aligned


def inject_global_css():
    """Delega al modulo di tema centralizzato l'iniezione del design system Obsidian/Slate."""
    _theme_inject_global_css()



def inject_dashboard_navigation():
    """
    Inietta il binding di navigazione per le metriche e i valori principali della dashboard.
    Consente di cliccare su 'Entrate Totali', 'Spese Ordinarie', 'Investimenti', ecc.
    per passare istantaneamente alla scheda o sub-scheda corrispondente.
    """
    components.html("""
    <script>
    (function() {
        const pDoc = window.parent.document;
        if (!pDoc) return;

        function findAndClickTab(tabKeyword, subtabKeyword) {
            const tabs = Array.from(pDoc.querySelectorAll('[data-testid="stTab"][role="tab"]'));
            const targetTab = tabs.find(t => t.innerText.toLowerCase().includes(tabKeyword.toLowerCase()));
            if (targetTab) {
                targetTab.click();
                targetTab.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                if (subtabKeyword) {
                    setTimeout(() => {
                        const updatedTabs = Array.from(pDoc.querySelectorAll('[data-testid="stTab"][role="tab"]'));
                        const sub = updatedTabs.find(t => t.innerText.toLowerCase().includes(subtabKeyword.toLowerCase()));
                        if (sub) {
                            sub.click();
                            sub.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                        }
                    }, 100);
                }
            }
        }

        function bindElements() {
            const metrics = Array.from(pDoc.querySelectorAll('[data-testid="stMetric"]'));
            metrics.forEach(m => {
                if (m.dataset.navBound === "1") return;

                const labelEl = m.querySelector('[data-testid="stMetricLabel"]');
                const rawText = labelEl ? labelEl.innerText.trim() : '';

                // Associa il deep-linking ai soli KPI esplicitamente marcati con freccia di navigazione
                if (!rawText.includes('↗')) return;

                let mainTab = null;
                let subTab = null;

                if (rawText.includes('Entrate')) {
                    mainTab = 'Entrate';
                } else if (rawText.includes('Spese')) {
                    mainTab = 'Spese';
                } else if (rawText.includes('Crediti')) {
                    mainTab = 'Crediti';
                } else if (rawText.includes('Debiti') || rawText.includes('Debito') || rawText.includes('Solvibilità')) {
                    mainTab = 'Modelli & Rischio';
                    subTab = 'Solvibilità';
                } else if (rawText.includes('Investimenti') || rawText.includes('Portafoglio Titoli') || rawText.includes('Patrimonio Netto')) {
                    mainTab = 'Patrimonio';
                } else if (rawText.includes('Liquidità Netta')) {
                    mainTab = 'Modelli & Rischio';
                    subTab = 'Solvibilità';
                } else if (rawText.includes('Liquidità')) {
                    mainTab = 'Panoramica';
                } else if (rawText.includes('Risparmio')) {
                    mainTab = 'Modelli & Rischio';
                }

                if (mainTab) {
                    m.dataset.navBound = "1";
                    m.dataset.navTarget = mainTab;
                    m.style.cursor = 'pointer';
                    m.setAttribute('title', `Clicca per aprire la scheda ${mainTab}${subTab ? ' (' + subTab + ')' : ''}`);
                    
                    m.addEventListener('click', function(e) {
                        e.stopPropagation();
                        findAndClickTab(mainTab, subTab);
                    });
                }
            });

            const actionEls = Array.from(pDoc.querySelectorAll('[data-nav-action]'));
            actionEls.forEach(el => {
                if (el.dataset.navBound === "1") return;
                el.dataset.navBound = "1";
                const action = el.getAttribute('data-nav-action');
                el.addEventListener('click', function(e) {
                    e.stopPropagation();
                    if (action === 'modelli-solvibilita') {
                        findAndClickTab('Modelli & Rischio', 'Solvibilità');
                    } else if (action === 'transazioni') {
                        findAndClickTab('Registro Transazioni');
                    } else if (action === 'patrimonio') {
                        findAndClickTab('Patrimonio');
                    }
                });
            });
        }

        bindElements();

        if (!window.parent._ftNavObserver) {
            const observer = new MutationObserver(() => {
                bindElements();
            });
            observer.observe(pDoc.body, { childList: true, subtree: true });
            window.parent._ftNavObserver = observer;
        }
    })();
    </script>
    """, height=0, width=0)


def main():
    start_auto_shutdown_watchdog()
    inject_global_css()

    if not authenticate():
        st.stop()

    db_ready, db_reason = _check_database_ready(DATABASE_PATH)
    if not db_ready:
        _render_empty_db_onboarding(DATABASE_PATH, db_reason)
        st.stop()

    inject_dashboard_navigation()

    if "hide_balances" not in st.session_state:
        st.session_state["hide_balances"] = False

    hide_mode = is_privacy_mode()

    with st.sidebar:
        st.markdown(
            f"""
            <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 0.6rem; padding-bottom: 0.5rem; border-bottom: 1px solid {BORDER_COLOR};">
                <div style="display: flex; align-items: center; gap: 9px;">
                    {_vault_emblem_svg(24)}
                    <div>
                        <div style="font-size: 14px; font-weight: 700; color: {TEXT_COLOR}; line-height: 1.2; letter-spacing: -0.015em;">Finance Tracker</div>
                        <div class="ft-mono" style="font-size: 10.5px; color: {TEXT_SUBTLE};">Relational OS · WAL</div>
                    </div>
                </div>
                <span class="ft-mono" style="font-size: 10px; font-weight: 600; color: #34d399; background: rgba(16, 185, 129, 0.10); border: 1px solid rgba(16, 185, 129, 0.25); padding: 2px 7px; border-radius: 9999px;">
                    ● Attivo
                </span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown(f"<div style='font-size: 10.5px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; color: {TEXT_SUBTLE}; margin-bottom: 4px;'>Operatività Rapida</div>", unsafe_allow_html=True)
        if st.button("➕ Nuova Transazione", key="btn_sb_new_tx", use_container_width=True, type="primary"):
            open_new_transaction_dialog()

        col_sb_act1, col_sb_act2 = st.columns(2)
        with col_sb_act1:
            if st.button("✏️ Modifica", key="btn_sb_edit_tx", use_container_width=True, help="Modifica una transazione esistente"):
                open_edit_transaction_dialog()
        with col_sb_act2:
            if st.button("💼 Saldi", key="btn_sb_edit_liq", use_container_width=True, help="Allinea le disponibilità liquide"):
                open_edit_liquidity_dialog()

        col_sb_lock, col_sb_priv = st.columns(2)
        with col_sb_lock:
            st.button(
                "🔒 Blocca",
                key="btn_sidebar_lock",
                on_click=lambda: st.session_state.update({"authenticated": False}),
                use_container_width=True,
                help="Blocca la sessione richiedendo nuovamente la passphrase",
            )
        with col_sb_priv:
            is_hidden_sb = st.session_state.get("hide_balances", False)
            sb_label = "👁️ Mostra" if is_hidden_sb else "🙈 Nascondi"
            if st.button(
                sb_label,
                key="btn_sidebar_privacy",
                use_container_width=True,
                help="Attiva o disattiva il mascheramento dei saldi",
            ):
                st.session_state["hide_balances"] = not is_hidden_sb
                st.rerun()

        st.markdown("---")
        st.markdown(f"<div style='font-size: 10.5px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; color: {TEXT_SUBTLE}; margin-bottom: 4px;'>Filtri Globali</div>", unsafe_allow_html=True)

    # Cache TTL 4 ore con cooldown di 15 minuti in offline per evitare timeout HTTP ripetuti ad ogni rerun della UI
    cache_status = default_container.market_price_adapter.get_cache_status(max_age_hours=4.0)
    offline_cooldown_ok = (time.time() - st.session_state.get("_market_offline_ts", 0.0)) > 900
    if not cache_status["is_fresh"] and offline_cooldown_ok:
        if default_container.market_price_adapter.is_online(timeout=2.0):
            try:
                with st.spinner("Aggiornamento periodico quotazioni di mercato via API (cache scaduta > 4 ore)..."):
                    res_sync = default_container.market_price_adapter.update_portfolio_prices(force=False, max_age_hours=4.0)
                    if res_sync:
                        st.cache_data.clear()
                        aggiornati = [f"{k} ({v.get('prezzo'):.2f} €)" for k, v in res_sync.items() if v.get("status") == "aggiornato"]
                        if aggiornati:
                            st.toast(f"Quotazioni aggiornate da API: {', '.join(aggiornati)}", icon="📈")
            except Exception:
                pass
        else:
            st.session_state["_market_offline_ts"] = time.time()

    df_tx, df_pat, df_cred, df_saldi_pat, df_op_inv = load_all_data()

    # Sincronizzazione idempotente delle ricorrenze dai 'Canoni e Contratti Attivi Oggi' (eseguita solo al cambio giorno/ledger)
    try:
        max_tx_id = int(df_tx["id"].max()) if not df_tx.empty else 0
        sync_sig = (time.strftime("%Y-%m-%d"), len(df_tx), max_tx_id)
        if st.session_state.get("_recurring_sync_sig") != sync_sig:
            df_spese_hist = df_tx[df_tx["tipologia"] == "spesa"] if not df_tx.empty else pd.DataFrame()
            contratti_rilevati = default_container.detect_leakage_usecase._audit_contracts(df_spese_hist)
            accounts_list = default_container.account_repo.get_all_accounts()
            acc_map = {a.nome: a.id for a in accounts_list}
            active_acc_id = next((a.id for a in accounts_list if a.attivo), accounts_list[0].id if accounts_list else 1)
            cats_map = default_container.account_repo.get_categories_map()
            default_container.recurring_usecase.sync_from_active_contracts(
                contratti=contratti_rilevati,
                df_tx=df_tx,
                account_id_by_name=acc_map,
                categories_map=cats_map,
                default_account_id=active_acc_id,
            )
            st.session_state["_recurring_sync_sig"] = sync_sig
        pending_occurrences = default_container.recurring_usecase.get_pending_queue()
    except Exception:
        pending_occurrences = []

    # Sidebar: Controller temporale unificato (tollera anche database iniziale privo di transazioni)
    if df_tx.empty:
        df_tx["anno"] = pd.Series(dtype=str)
        anni_unici_asc = [str(time.localtime().tm_year)]
        anni_unici_desc = [str(time.localtime().tm_year)]
    else:
        df_tx["anno"] = df_tx["data"].str.slice(0, 4)
        anni_unici_asc = sorted(list(df_tx["anno"].unique()))
        anni_unici_desc = sorted(list(df_tx["anno"].unique()), reverse=True)

    nomi_mesi_it = {
        "01": "Gennaio", "02": "Febbraio", "03": "Marzo", "04": "Aprile",
        "05": "Maggio", "06": "Giugno", "07": "Luglio", "08": "Agosto",
        "09": "Settembre", "10": "Ottobre", "11": "Novembre", "12": "Dicembre",
    }

    with st.sidebar:
        tipo_filtro_tempo = st.radio(
            "Orizzonte Temporale:",
            ["Singolo Esercizio", "Singolo Mese", "A partire da un anno...", "Tutto lo Storico"],
            index=0,
            key="sb_time_horizon",
            label_visibility="collapsed",
        )

        anno_filtro_inizio = None
        anno_filtro_singolo = None
        mese_filtro_singolo = None
        data_inizio_filtro = None
        tx_start_date = None
        tx_end_date = None

        if tipo_filtro_tempo == "Singolo Esercizio":
            anno_filtro_singolo = st.selectbox("Esercizio:", anni_unici_desc, index=0, key="sb_year_select")
            tx_start_date = f"{anno_filtro_singolo}-01-01"
            tx_end_date = f"{anno_filtro_singolo}-12-31"
            filtered_tx = df_tx[df_tx["anno"] == anno_filtro_singolo].copy()
            df_pat_view = df_pat[df_pat["data"].str.slice(0, 4) == anno_filtro_singolo].copy()
            titolo_tempo = f"Esercizio {anno_filtro_singolo}"

            anno_int = int(anno_filtro_singolo)
            snap_curr = df_saldi_pat[(df_saldi_pat["anno"] == anno_int) & (df_saldi_pat["sezione"] == "disponibilita_liquide")]
            if not snap_curr.empty:
                saldo_periodo = snap_curr["importo"].sum()
                label_liquidita = f"Liquidità ({anno_filtro_singolo})"
                snap_prec = df_saldi_pat[(df_saldi_pat["anno"] == anno_int - 1) & (df_saldi_pat["sezione"] == "disponibilita_liquide")]
                if not snap_prec.empty:
                    delta_val = saldo_periodo - snap_prec["importo"].sum()
                    metric_delta = f"{delta_val:+,.2f} € vs {anno_int - 1}"
                else:
                    metric_delta = None
            elif not df_pat_view.empty:
                saldo_periodo = df_pat_view["saldo_progressivo"].iloc[-1]
                saldo_apertura = df_pat_view["saldo_progressivo"].iloc[0]
                delta_periodo = saldo_periodo - saldo_apertura
                label_liquidita = f"Liquidità ({anno_filtro_singolo})"
                metric_delta = f"{delta_periodo:+,.2f} € nel {anno_filtro_singolo}"
            else:
                saldo_periodo = 0.0
                label_liquidita = f"Liquidità ({anno_filtro_singolo})"
                metric_delta = None

        elif tipo_filtro_tempo == "Singolo Mese":
            col_sb_yr, col_sb_mo = st.columns([1, 1.25])
            with col_sb_yr:
                anno_m_sel = st.selectbox("Esercizio:", anni_unici_desc, index=0, key="sb_month_filter_year")
            mesi_anno = sorted(
                list(df_tx[df_tx["anno"] == str(anno_m_sel)]["data"].str.slice(5, 7).unique()),
                reverse=True,
            )
            if not mesi_anno:
                mesi_anno = [f"{time.localtime().tm_mon:02d}"]
            with col_sb_mo:
                mese_m_sel = st.selectbox(
                    "Mese:",
                    mesi_anno,
                    format_func=lambda m: nomi_mesi_it.get(m, m),
                    index=0,
                    key="sb_month_filter_val",
                )
            anno_filtro_singolo = str(anno_m_sel)
            mese_filtro_singolo = f"{anno_m_sel}-{mese_m_sel}"
            tx_start_date = f"{mese_filtro_singolo}-01"
            tx_end_date = f"{mese_filtro_singolo}-31"
            nome_mese = nomi_mesi_it.get(mese_m_sel, mese_m_sel)
            titolo_tempo = f"{nome_mese} {anno_m_sel}"

            filtered_tx = df_tx[df_tx["data"].str.slice(0, 7) == mese_filtro_singolo].copy()
            df_pat_raw_m = df_pat[df_pat["data"].str.slice(0, 7) == mese_filtro_singolo].copy()

            saldo_periodo, delta_mese_val, df_pat_view = compute_monthly_liquidity_balance(
                df_tx=df_tx,
                df_saldi_pat=df_saldi_pat,
                df_pat_view=df_pat_raw_m,
                df_pat_all=df_pat,
                anno_sel=anno_filtro_singolo,
                mese_sel=str(mese_m_sel),
            )
            label_liquidita = f"Liquidità ({nome_mese} {anno_m_sel})"
            metric_delta = f"{delta_mese_val:+,.2f} € nel mese" if delta_mese_val is not None else None

        elif tipo_filtro_tempo == "A partire da un anno...":
            default_idx = len(anni_unici_asc) - 1 if anni_unici_asc else 0
            anno_filtro_inizio = st.selectbox("Anno di Inizio:", anni_unici_asc, index=default_idx, key="sb_start_year")
            data_inizio_filtro = f"{anno_filtro_inizio}-01-01"
            tx_start_date = data_inizio_filtro
            tx_end_date = None
            filtered_tx = df_tx[df_tx["data"] >= data_inizio_filtro].copy()
            df_pat_view = df_pat[df_pat["data"] >= data_inizio_filtro].copy()
            titolo_tempo = f"dal 1° Gen {anno_filtro_inizio} ad oggi"

            latest_yr = int(df_saldi_pat["anno"].max()) if not df_saldi_pat.empty else None
            snap_latest = df_saldi_pat[(df_saldi_pat["anno"] == latest_yr) & (df_saldi_pat["sezione"] == "disponibilita_liquide")] if latest_yr else pd.DataFrame()
            if not snap_latest.empty:
                saldo_periodo = snap_latest["importo"].sum()
                label_liquidita = f"Liquidità ({latest_yr})"
                metric_delta = None
            elif not df_pat_view.empty:
                saldo_periodo = df_pat_view["saldo_progressivo"].iloc[-1]
                saldo_apertura = df_pat_view["saldo_progressivo"].iloc[0]
                delta_periodo = saldo_periodo - saldo_apertura
                label_liquidita = "Liquidità Attuale"
                metric_delta = f"{delta_periodo:+,.2f} € dal {anno_filtro_inizio}"
            else:
                saldo_periodo = 0.0
                label_liquidita = "Liquidità Attuale"
                metric_delta = None

        else:
            filtered_tx = df_tx.copy()
            df_pat_view = df_pat.copy()
            titolo_tempo = "Storico Completo"
            latest_yr = int(df_saldi_pat["anno"].max()) if not df_saldi_pat.empty else None
            snap_latest = df_saldi_pat[(df_saldi_pat["anno"] == latest_yr) & (df_saldi_pat["sezione"] == "disponibilita_liquide")] if latest_yr else pd.DataFrame()
            if not snap_latest.empty:
                saldo_periodo = snap_latest["importo"].sum()
                label_liquidita = f"Liquidità ({latest_yr})"
                metric_delta = None
            else:
                label_liquidita = "Liquidità Attuale"
                saldo_periodo = df_pat["saldo_progressivo"].iloc[-1] if not df_pat.empty else 0.0
                metric_delta = None

        # Il perimetro contabile è per definizione consolidato su tutti i conti personali dell'utente.
        # Il dettaglio per singolo istituto e giacenza è presidiato nella scheda 'Panoramica -> Composizione Liquidità'.

    # Barra superiore con stato DB e toggle Privacy Mode
    col_hdr_main, col_hdr_actions = st.columns([4.45, 0.55])
    with col_hdr_main:
        st.markdown(
            f"""
            <div style="display: flex; flex-direction: column; gap: 4px;">
                <div style="display: flex; align-items: center; gap: 10px;">
                    <span style="font-size: 1.6rem; font-weight: 700; color: {TEXT_COLOR}; letter-spacing: -0.025em;">Finance Tracker</span>
                    <span style="font-size: 1.15rem; color: {TEXT_SUBTLE}; font-weight: 400;">/</span>
                    <span style="font-size: 1.2rem; font-weight: 600; color: #93c5fd; letter-spacing: -0.015em;">Dashboard Esecutiva</span>
                </div>
                <div style="display: flex; align-items: center; gap: 14px; font-size: 12px; color: {TEXT_SUBTLE};">
                    <span>Finestra: <b style="color: {TEXT_COLOR};">{titolo_tempo}</b></span>
                    <span>•</span>
                    <span>Perimetro: <b style="color: {TEXT_COLOR};">Patrimonio Consolidato</b></span>
                    <span>•</span>
                    <span class="ft-mono" style="font-size: 11px; color: {"#38bdf8" if os.environ.get("FINANCE_TRACKER_DEV_MODE") == "1" else "#10b981"};">{"● Sandbox WAL (Demo)" if os.environ.get("FINANCE_TRACKER_DEV_MODE") == "1" else "● SQLite WAL"}</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with col_hdr_actions:
        top_btn_label = "👁️ Saldi Nascosti" if hide_mode else "🙈 Nascondi Saldi"
        if st.button(
            top_btn_label,
            key="btn_header_privacy",
            use_container_width=True,
            help="Clicca per mascherare o mostrare tutti i saldi e le cifre contabili a display",
        ):
            st.session_state["hide_balances"] = not hide_mode
            st.rerun()

    st.markdown("<div style='margin-top: 0.4rem;'></div>", unsafe_allow_html=True)

    # Calcolo KPI Globali / Filtrati
    entrate = filtered_tx[filtered_tx["tipologia"].isin(["entrata", "rimborso_credito"])]["importo"].sum()
    spese = filtered_tx[filtered_tx["tipologia"].isin(["spesa", "beneficienza"])]["importo"].sum()
    investimenti_manuali = filtered_tx[filtered_tx["tipologia"] == "investimento"]["importo"].sum()

    # Consolidamento investimenti broker per la medesima finestra temporale
    if tipo_filtro_tempo == "Singolo Esercizio":
        df_op_fil = df_op_inv[(df_op_inv["data"].str.slice(0, 4) == str(anno_filtro_singolo)) & (df_op_inv["tipo_operazione"] == "acquisto")]
    elif tipo_filtro_tempo == "Singolo Mese":
        df_op_fil = df_op_inv[(df_op_inv["data"].str.slice(0, 7) == str(mese_filtro_singolo)) & (df_op_inv["tipo_operazione"] == "acquisto")]
    elif tipo_filtro_tempo == "A partire da un anno...":
        df_op_fil = df_op_inv[(df_op_inv["data"] >= data_inizio_filtro) & (df_op_inv["tipo_operazione"] == "acquisto")]
    else:
        df_op_fil = df_op_inv[df_op_inv["tipo_operazione"] == "acquisto"]

    investimenti_broker = df_op_fil["totale"].sum() if not df_op_fil.empty else 0.0
    investimenti_totali = investimenti_manuali + investimenti_broker

    # Calcola flusso netto e tasso di risparmio dopo aver dedotto sia spese correnti sia allocazioni investite
    risparmio_primario = entrate - spese
    flusso_netto = entrate - spese - investimenti_totali
    tasso_risparmio_netto = (flusso_netto / entrate * 100.0) if entrate > 0 else 0.0
    margine_primario_pct = (risparmio_primario / entrate * 100.0) if entrate > 0 else 0.0

    valore_portafoglio_live = load_portfolio_summary_value()

    kpi_col1, kpi_col2, kpi_col3, kpi_col4, kpi_col5 = st.columns(5)

    with kpi_col1:
        if hide_mode:
            st.metric(f"{label_liquidita} ↗", "•••• €", help="Clicca per visualizzare la scheda Panoramica e la gestione liquidità")
        elif metric_delta:
            st.metric(f"{label_liquidita} ↗", f"{saldo_periodo:,.2f} €", metric_delta, help="Clicca per visualizzare la scheda Panoramica e la gestione liquidità")
        else:
            st.metric(f"{label_liquidita} ↗", f"{saldo_periodo:,.2f} €", help="Clicca per visualizzare la scheda Panoramica e la gestione liquidità")

    with kpi_col2:
        st.metric("Entrate Totali ↗", format_currency(entrate, hide=hide_mode), help="Clicca per visualizzare la scheda dettagliata delle Entrate")

    with kpi_col3:
        label_spese = f"Spese ({titolo_tempo}) ↗" if tipo_filtro_tempo == "Singolo Mese" else "Spese Ordinarie ↗"
        st.metric(label_spese, format_currency(spese, hide=hide_mode), help="Clicca per visualizzare la scheda dettagliata delle Spese")

    with kpi_col4:
        if hide_mode:
            st.metric("Investimenti ↗", "•••• €", delta="Live: •••• €", delta_color="off", help="Clicca per visualizzare la scheda Patrimonio & Investimenti")
        else:
            st.metric(
                "Investimenti ↗",
                f"{investimenti_totali:,.2f} €",
                delta=f"Portafoglio: {valore_portafoglio_live:,.2f} €",
                delta_color="off",
                help="Clicca per visualizzare la scheda Patrimonio & Investimenti",
            )

    with kpi_col5:
        if hide_mode:
            st.metric("Tasso di Risparmio ↗", "•••• %", delta="•••• €", delta_color="off", help="Clicca per visualizzare i Modelli Econometrici & Analisi Rischio")
        elif tasso_risparmio_netto < 0:
            st.metric(
                "Tasso di Risparmio ↗",
                f"{tasso_risparmio_netto:.1f} %",
                delta=f"{flusso_netto:,.2f} € (Deficit)",
                delta_color="normal",
                help=(
                    f"Clicca per aprire Modelli & Rischio. Tasso di Risparmio netto dedotti spese e investimenti: (Entrate - Spese - Investimenti) / Entrate. "
                    f"Margine primario ante-investimenti: {margine_primario_pct:.1f}% ({risparmio_primario:+,.2f} €)."
                ),
            )
        else:
            st.metric(
                "Tasso di Risparmio ↗",
                f"{tasso_risparmio_netto:.1f} %",
                delta=f"{flusso_netto:+,.2f} € (Surplus)",
                delta_color="normal",
                help=(
                    f"Clicca per aprire Modelli & Rischio. Tasso di Risparmio netto dedotti spese e investimenti: (Entrate - Spese - Investimenti) / Entrate. "
                    f"Margine primario ante-investimenti: {margine_primario_pct:.1f}% ({risparmio_primario:+,.2f} €)."
                ),
            )

    tab_overview, tab_entrate, tab_spese, tab_patrimonio, tab_crediti, tab_analytics, tab_dati = st.tabs([
        "📈 Panoramica",
        "💼 Entrate",
        "🏷️ Spese",
        "🏛️ Patrimonio",
        "🤝 Crediti",
        "🔬 Modelli & Rischio",
        "📄 Registro Transazioni",
    ])

    with tab_overview:
        render_overview_tab(
            df_tx,
            df_pat_view,
            filtered_tx,
            titolo_tempo,
            df_saldi_pat=df_saldi_pat,
            df_op_inv=df_op_inv,
            anno_filtro_singolo=anno_filtro_singolo,
            mese_filtro_singolo=mese_filtro_singolo,
            pending_occurrences=pending_occurrences,
        )

    with tab_entrate:
        render_income_tab(
            filtered_tx=filtered_tx,
            titolo_tempo=titolo_tempo,
            tipo_filtro_tempo=tipo_filtro_tempo,
            anno_filtro_singolo=anno_filtro_singolo,
            mese_filtro_singolo=mese_filtro_singolo,
            data_inizio_filtro=data_inizio_filtro,
        )

    with tab_spese:
        render_expenses_tab(
            filtered_tx=filtered_tx,
            titolo_tempo=titolo_tempo,
            tipo_filtro_tempo=tipo_filtro_tempo,
            anno_filtro_singolo=anno_filtro_singolo,
            mese_filtro_singolo=mese_filtro_singolo,
            df_tx_all=df_tx,
        )

    with tab_patrimonio:
        render_investments_tab(anno_filtro_inizio, anno_filtro_singolo, titolo_tempo)

    with tab_crediti:
        render_credits_tab(df_cred, df_tx=df_tx)

    with tab_analytics:
        render_analytics_tab(df_tx)

    with tab_dati:
        render_transactions_tab(
            filtered_tx,
            start_date=tx_start_date,
            end_date=tx_end_date,
            server_side=True,
        )


if __name__ == "__main__":
    main()
