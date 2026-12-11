-- ==============================================================================
-- Schema Relazionale SQLite per Sistema Personale di Gestione Finanziaria
-- ==============================================================================

PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

-- 1. Tabella Conti Finanziari
CREATE TABLE IF NOT EXISTS conti (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL UNIQUE,
    istituto TEXT NOT NULL,
    valuta TEXT NOT NULL DEFAULT 'EUR',
    saldo_iniziale REAL NOT NULL DEFAULT 0.00,
    attivo INTEGER NOT NULL DEFAULT 1 CHECK (attivo IN (0, 1)),
    creato_il TEXT DEFAULT (datetime('now'))
);

-- 2. Tabella Categorie (Spese)
CREATE TABLE IF NOT EXISTS categorie (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL UNIQUE,
    macrocategoria TEXT NOT NULL DEFAULT 'Spese Ordinarie',
    attiva INTEGER NOT NULL DEFAULT 1 CHECK (attiva IN (0, 1))
);

-- 3. Tabella Transazioni con vincoli di integrità condizionale
CREATE TABLE IF NOT EXISTS transazioni (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    data TEXT NOT NULL, -- Formato ISO 8601: YYYY-MM-DD
    tipologia TEXT NOT NULL CHECK (
        tipologia IN ('spesa', 'entrata', 'investimento', 'beneficienza', 'credito', 'rimborso_credito')
    ),
    importo REAL NOT NULL CHECK (importo != 0),
    conto_id INTEGER NOT NULL REFERENCES conti(id) ON DELETE RESTRICT,
    categoria_id INTEGER REFERENCES categorie(id) ON DELETE RESTRICT,
    controparte TEXT,
    credito_origine_id INTEGER REFERENCES transazioni(id) ON DELETE RESTRICT,
    descrizione TEXT,
    source_hash TEXT UNIQUE,
    creato_il TEXT DEFAULT (datetime('now')),

    -- Categoria: obbligatoria e valida solo per le spese
    CHECK (
        (tipologia = 'spesa' AND categoria_id IS NOT NULL) OR
        (tipologia != 'spesa' AND categoria_id IS NULL)
    ),

    -- Controparte: obbligatoria e valida solo per crediti e rimborsi
    CHECK (
        (tipologia IN ('credito', 'rimborso_credito') AND controparte IS NOT NULL AND trim(controparte) != '') OR
        (tipologia NOT IN ('credito', 'rimborso_credito') AND controparte IS NULL)
    ),

    -- Credito origine: valido solo per rimborsi di crediti (opzionale per rimborsi non collegati)
    CHECK (
        (tipologia = 'rimborso_credito') OR
        (tipologia != 'rimborso_credito' AND credito_origine_id IS NULL)
    )
);

-- Indici analitici per ottimizzazione interrogazioni
CREATE INDEX IF NOT EXISTS idx_transazioni_data ON transazioni(data DESC);
CREATE INDEX IF NOT EXISTS idx_transazioni_conto ON transazioni(conto_id, data);
CREATE INDEX IF NOT EXISTS idx_transazioni_categoria ON transazioni(categoria_id, data);
CREATE INDEX IF NOT EXISTS idx_transazioni_crediti ON transazioni(controparte, data);

-- Viste analitiche e aggregazioni

-- Vista 1: Aggregazione mensile per tipologia
CREATE VIEW IF NOT EXISTS v_aggregazione_mensile_tipologia AS
SELECT 
    substr(data, 1, 7) AS periodo,
    tipologia,
    COUNT(id) AS numero_transazioni,
    ROUND(SUM(importo), 2) AS totale_importo
FROM transazioni
GROUP BY substr(data, 1, 7), tipologia
ORDER BY periodo DESC, tipologia;

-- Vista 2: Spese mensili per categoria con incidenza percentuale
CREATE VIEW IF NOT EXISTS v_spese_mensili_categoria AS
WITH totali_mese AS (
    SELECT 
        substr(data, 1, 7) AS periodo,
        SUM(importo) AS totale_spese_mese
    FROM transazioni
    WHERE tipologia = 'spesa'
    GROUP BY substr(data, 1, 7)
)
SELECT 
    t.periodo,
    c.macrocategoria,
    c.nome AS categoria,
    ROUND(SUM(tr.importo), 2) AS totale_speso,
    ROUND(SUM(tr.importo) * 100.0 / NULLIF(t.totale_spese_mese, 0), 2) AS percentuale_su_spese_mese
FROM transazioni tr
JOIN categorie c ON tr.categoria_id = c.id
JOIN totali_mese t ON substr(tr.data, 1, 7) = t.periodo
WHERE tr.tipologia = 'spesa'
GROUP BY t.periodo, c.macrocategoria, c.nome
ORDER BY t.periodo DESC, totale_speso DESC;

-- Vista 3: Monitoraggio e saldo crediti aperti (con riconciliazione per persona e allocazione cumulativa rimborsi)
CREATE VIEW IF NOT EXISTS v_stato_crediti AS
WITH crediti_emessi AS (
    SELECT 
        id AS credito_id,
        data AS data_erogazione,
        controparte,
        importo AS importo_erogato,
        descrizione,
        SUM(importo) OVER (PARTITION BY controparte ORDER BY data ASC, id ASC) AS erogato_progressivo,
        SUM(importo) OVER (PARTITION BY controparte) AS totale_erogato_persona
    FROM transazioni
    WHERE tipologia = 'credito' 
      AND (controparte IS NULL OR (controparte != 'Familiare' AND controparte != 'Riporto Crediti Pregressi (2022)'))
),
rimborsi_totali_persona AS (
    SELECT 
        controparte,
        SUM(importo) AS totale_rimborsato_persona,
        MAX(data) AS ultima_data_rimborso
    FROM transazioni
    WHERE tipologia = 'rimborso_credito' 
      AND (controparte IS NULL OR (controparte != 'Familiare' AND controparte != 'Riporto Crediti Pregressi (2022)'))
    GROUP BY controparte
)
SELECT 
    c.credito_id,
    c.data_erogazione,
    c.controparte,
    ROUND(c.importo_erogato, 2) AS importo_erogato,
    ROUND(
        CASE 
            WHEN COALESCE(r.totale_rimborsato_persona, 0.0) >= (c.totale_erogato_persona - 0.50) THEN c.importo_erogato
            WHEN COALESCE(r.totale_rimborsato_persona, 0.0) >= c.erogato_progressivo THEN c.importo_erogato
            WHEN COALESCE(r.totale_rimborsato_persona, 0.0) > (c.erogato_progressivo - c.importo_erogato) 
                THEN COALESCE(r.totale_rimborsato_persona, 0.0) - (c.erogato_progressivo - c.importo_erogato)
            ELSE 0.0
        END, 2
    ) AS totale_rimborsato,
    ROUND(
        CASE 
            WHEN COALESCE(r.totale_rimborsato_persona, 0.0) >= (c.totale_erogato_persona - 0.50) THEN 0.0
            WHEN COALESCE(r.totale_rimborsato_persona, 0.0) >= c.erogato_progressivo THEN 0.0
            WHEN COALESCE(r.totale_rimborsato_persona, 0.0) > (c.erogato_progressivo - c.importo_erogato) 
                THEN c.erogato_progressivo - COALESCE(r.totale_rimborsato_persona, 0.0)
            ELSE c.importo_erogato
        END, 2
    ) AS debito_residuo,
    CASE 
        WHEN COALESCE(r.totale_rimborsato_persona, 0.0) >= (c.totale_erogato_persona - 0.50) THEN 'CHIUSO'
        WHEN COALESCE(r.totale_rimborsato_persona, 0.0) >= c.erogato_progressivo THEN 'CHIUSO'
        WHEN COALESCE(r.totale_rimborsato_persona, 0.0) > (c.erogato_progressivo - c.importo_erogato) THEN 'PARZIALE'
        ELSE 'APERTO'
    END AS stato_credito,
    r.ultima_data_rimborso,
    c.descrizione
FROM crediti_emessi c
LEFT JOIN rimborsi_totali_persona r ON c.controparte = r.controparte
ORDER BY debito_residuo DESC, c.data_erogazione ASC;

-- Vista 4: Andamento progressivo del patrimonio liquido
CREATE VIEW IF NOT EXISTS v_andamento_patrimoniale AS
WITH flussi_cassa AS (
    SELECT 
        id,
        data,
        conto_id,
        tipologia,
        CASE 
            WHEN tipologia IN ('entrata', 'rimborso_credito') THEN importo
            WHEN tipologia IN ('spesa', 'investimento', 'beneficienza', 'credito') THEN -importo
            ELSE 0.00
        END AS variazione
    FROM transazioni
)
SELECT 
    f.id AS transazione_id,
    f.data,
    c.nome AS conto_nome,
    f.tipologia,
    ROUND(f.variazione, 2) AS variazione,
    ROUND(SUM(f.variazione) OVER (ORDER BY f.data ASC, f.id ASC ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW), 2) AS saldo_progressivo
FROM flussi_cassa f
JOIN conti c ON f.conto_id = c.id
ORDER BY f.data ASC, f.id ASC;

-- 4. Tabella Strumenti Finanziari
CREATE TABLE IF NOT EXISTS strumenti_finanziari (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL UNIQUE,
    isin TEXT UNIQUE,
    nome TEXT NOT NULL,
    asset_class TEXT NOT NULL DEFAULT 'Azionario',
    attivo INTEGER NOT NULL DEFAULT 1 CHECK (attivo IN (0, 1)),
    creato_il TEXT DEFAULT (datetime('now'))
);

-- 5. Tabella Operazioni Investimenti e PAC
CREATE TABLE IF NOT EXISTS operazioni_investimenti (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    transazione_id INTEGER REFERENCES transazioni(id) ON DELETE SET NULL,
    strumento_id INTEGER NOT NULL REFERENCES strumenti_finanziari(id) ON DELETE RESTRICT,
    data TEXT NOT NULL,
    tipo_operazione TEXT NOT NULL CHECK (tipo_operazione IN ('acquisto', 'vendita', 'dividendo', 'deposito')),
    quote REAL NOT NULL CHECK (quote > 0),
    prezzo_unitario REAL NOT NULL CHECK (prezzo_unitario >= 0),
    commissioni REAL NOT NULL DEFAULT 0.00 CHECK (commissioni >= 0),
    totale REAL NOT NULL,
    note TEXT,
    source_hash TEXT UNIQUE,
    creato_il TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_op_investimenti_data ON operazioni_investimenti(data DESC);
CREATE INDEX IF NOT EXISTS idx_op_investimenti_strumento ON operazioni_investimenti(strumento_id);

-- 6. Tabella Prezzi di Mercato Correnti (Quotazioni Live / Cached)
CREATE TABLE IF NOT EXISTS prezzi_mercato (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    strumento_id INTEGER NOT NULL UNIQUE REFERENCES strumenti_finanziari(id) ON DELETE CASCADE,
    prezzo_corrente REAL NOT NULL,
    valuta TEXT NOT NULL DEFAULT 'EUR',
    data_aggiornamento TEXT NOT NULL DEFAULT (datetime('now')),
    fonte TEXT DEFAULT 'Yahoo Finance'
);

-- Vista 5: Sintesi Portafoglio Titoli per Strumento (PMC, Commissioni, Prezzo Attuale, Rendimento)
DROP VIEW IF EXISTS v_portafoglio_sintesi;
CREATE VIEW v_portafoglio_sintesi AS
WITH base_operazioni AS (
    SELECT 
        s.id AS strumento_id,
        s.ticker,
        s.isin,
        s.nome,
        s.asset_class,
        SUM(CASE WHEN o.tipo_operazione = 'acquisto' THEN o.quote WHEN o.tipo_operazione = 'vendita' THEN -o.quote ELSE 0 END) AS quote_possedute,
        SUM(CASE WHEN o.tipo_operazione = 'acquisto' THEN o.totale WHEN o.tipo_operazione = 'vendita' THEN -o.totale ELSE 0 END) AS capitale_investito_netto,
        SUM(CASE WHEN o.tipo_operazione = 'acquisto' THEN o.commissioni ELSE 0 END) AS totale_commissioni,
        SUM(CASE WHEN o.tipo_operazione = 'dividendo' THEN o.totale ELSE 0 END) AS totale_dividendi
    FROM strumenti_finanziari s
    JOIN operazioni_investimenti o ON s.id = o.strumento_id
    GROUP BY s.id, s.ticker, s.isin, s.nome, s.asset_class
)
SELECT 
    b.strumento_id,
    b.ticker,
    b.isin,
    b.nome,
    b.asset_class,
    ROUND(b.quote_possedute, 4) AS quote_possedute,
    ROUND(b.totale_commissioni, 2) AS totale_commissioni,
    ROUND(b.capitale_investito_netto, 2) AS capitale_investito_netto,
    ROUND(b.totale_dividendi, 2) AS totale_dividendi,
    CASE 
        WHEN b.quote_possedute > 0 
        THEN ROUND(b.capitale_investito_netto / b.quote_possedute, 4)
        ELSE 0.0 
    END AS pmc,
    ROUND(COALESCE(p.prezzo_corrente, CASE WHEN b.quote_possedute > 0 THEN b.capitale_investito_netto / b.quote_possedute ELSE 0.0 END), 4) AS prezzo_attuale,
    ROUND(b.quote_possedute * COALESCE(p.prezzo_corrente, CASE WHEN b.quote_possedute > 0 THEN b.capitale_investito_netto / b.quote_possedute ELSE 0.0 END), 2) AS valore_mercato,
    ROUND((b.quote_possedute * COALESCE(p.prezzo_corrente, CASE WHEN b.quote_possedute > 0 THEN b.capitale_investito_netto / b.quote_possedute ELSE 0.0 END)) - b.capitale_investito_netto, 2) AS plusvalenza_euro,
    CASE 
        WHEN b.capitale_investito_netto > 0 
        THEN ROUND((((b.quote_possedute * COALESCE(p.prezzo_corrente, CASE WHEN b.quote_possedute > 0 THEN b.capitale_investito_netto / b.quote_possedute ELSE 0.0 END)) - b.capitale_investito_netto) * 100.0) / b.capitale_investito_netto, 2)
        ELSE 0.0 
    END AS rendimento_pct,
    ROUND(((b.quote_possedute * COALESCE(p.prezzo_corrente, CASE WHEN b.quote_possedute > 0 THEN b.capitale_investito_netto / b.quote_possedute ELSE 0.0 END)) - b.capitale_investito_netto) + b.totale_dividendi, 2) AS total_return_euro,
    CASE 
        WHEN b.capitale_investito_netto > 0 
        THEN ROUND(((((b.quote_possedute * COALESCE(p.prezzo_corrente, CASE WHEN b.quote_possedute > 0 THEN b.capitale_investito_netto / b.quote_possedute ELSE 0.0 END)) - b.capitale_investito_netto) + b.totale_dividendi) * 100.0) / b.capitale_investito_netto, 2)
        ELSE 0.0 
    END AS total_return_pct,
    p.data_aggiornamento AS data_quotazione
FROM base_operazioni b
LEFT JOIN prezzi_mercato p ON b.strumento_id = p.strumento_id;

-- 8. Tabella Saldi da Stato Patrimoniale (Snapshot Annuali Excel)
CREATE TABLE IF NOT EXISTS saldi_patrimonio_annuali (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    anno INTEGER NOT NULL,
    sezione TEXT NOT NULL, -- 'disponibilita_liquide', 'immobilizzazioni_materiali', 'immobilizzazioni_finanziarie', 'crediti', 'debiti'
    voce TEXT NOT NULL,
    importo REAL NOT NULL,
    data_rilevazione TEXT NOT NULL,
    source_file TEXT NOT NULL,
    creato_il TEXT DEFAULT (datetime('now', 'localtime')),
    UNIQUE(anno, sezione, voce)
);


-- 9. Tabella Sorgenti Entrate (Modulo Strategico Ricavi)
CREATE TABLE IF NOT EXISTS sorgenti_entrate (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL UNIQUE,
    natura TEXT NOT NULL CHECK (natura IN ('ricorrente', 'una_tantum', 'capitale')),
    canale TEXT NOT NULL CHECK (canale IN ('lavoro_dipendente', 'consulenza_progetti', 'investimenti', 'side_business', 'straordinarie', 'borse_studio', 'trasferimenti_familiari')),
    controparte_principale TEXT,
    attiva INTEGER NOT NULL DEFAULT 1 CHECK (attiva IN (0, 1)),
    note TEXT,
    creato_il TEXT DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_sorgenti_canale ON sorgenti_entrate(canale, natura);

-- 10. Tabella Entrate Dettaglio (Associazione 1:1 con Transazioni di Entrata)
CREATE TABLE IF NOT EXISTS entrate_dettaglio (
    transazione_id INTEGER PRIMARY KEY REFERENCES transazioni(id) ON DELETE CASCADE,
    sorgente_id INTEGER NOT NULL REFERENCES sorgenti_entrate(id) ON DELETE RESTRICT,
    progetto_commessa TEXT,
    ore_stimate REAL CHECK (ore_stimate >= 0),
    tasso_orario_calcolato REAL CHECK (tasso_orario_calcolato >= 0),
    creato_il TEXT DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_entrate_dettaglio_sorgente ON entrate_dettaglio(sorgente_id);

-- 11. Viste Analitiche per il Modulo Entrate & Generazione
DROP VIEW IF EXISTS v_entrate_dettaglio;
CREATE VIEW v_entrate_dettaglio AS
SELECT 
    t.id AS transazione_id,
    t.data,
    substr(t.data, 1, 7) AS periodo,
    substr(t.data, 1, 4) AS anno,
    t.conto_id,
    c.nome AS conto_nome,
    t.importo,
    t.descrizione,
    s.id AS sorgente_id,
    COALESCE(s.nome, 'Non Classificata') AS sorgente_nome,
    COALESCE(s.natura, 'una_tantum') AS natura,
    COALESCE(s.canale, 'straordinarie') AS canale,
    COALESCE(s.controparte_principale, t.controparte, 'Non Specificata') AS controparte,
    ed.progetto_commessa,
    ed.ore_stimate,
    ed.tasso_orario_calcolato
FROM transazioni t
JOIN conti c ON t.conto_id = c.id
LEFT JOIN entrate_dettaglio ed ON t.id = ed.transazione_id
LEFT JOIN sorgenti_entrate s ON ed.sorgente_id = s.id
WHERE t.tipologia = 'entrata';

DROP VIEW IF EXISTS v_diversificazione_entrate_mensile;
CREATE VIEW v_diversificazione_entrate_mensile AS
WITH quote_sorgente AS (
    SELECT 
        periodo,
        sorgente_nome,
        natura,
        canale,
        SUM(importo) AS importo_sorgente
    FROM v_entrate_dettaglio
    GROUP BY periodo, sorgente_nome, natura, canale
),
totali_mese AS (
    SELECT 
        periodo,
        SUM(importo_sorgente) AS totale_entrate_mese,
        SUM(CASE WHEN natura = 'ricorrente' THEN importo_sorgente ELSE 0.0 END) AS entrate_ricorrenti,
        SUM(CASE WHEN natura = 'una_tantum' THEN importo_sorgente ELSE 0.0 END) AS entrate_una_tantum,
        SUM(CASE WHEN natura = 'capitale' THEN importo_sorgente ELSE 0.0 END) AS entrate_capitale
    FROM quote_sorgente
    GROUP BY periodo
)
SELECT 
    q.periodo,
    q.sorgente_nome,
    q.natura,
    q.canale,
    ROUND(q.importo_sorgente, 2) AS importo_sorgente,
    ROUND(t.totale_entrate_mese, 2) AS totale_entrate_mese,
    ROUND((q.importo_sorgente * 100.0) / NULLIF(t.totale_entrate_mese, 0), 2) AS quota_percentuale,
    ROUND(((q.importo_sorgente * 100.0) / NULLIF(t.totale_entrate_mese, 0)) * ((q.importo_sorgente * 100.0) / NULLIF(t.totale_entrate_mese, 0)), 2) AS hhi_component,
    ROUND(t.entrate_ricorrenti, 2) AS totale_ricorrenti_mese,
    ROUND(t.entrate_una_tantum, 2) AS totale_una_tantum_mese,
    ROUND(t.entrate_capitale, 2) AS totale_capitale_mese,
    ROUND((t.entrate_ricorrenti * 100.0) / NULLIF(t.totale_entrate_mese, 0), 2) AS incidenza_ricorrente_pct
FROM quote_sorgente q
JOIN totali_mese t ON q.periodo = t.periodo
ORDER BY q.periodo DESC, q.importo_sorgente DESC;

DROP VIEW IF EXISTS v_capacita_generazione_economica;
CREATE VIEW v_capacita_generazione_economica AS
WITH serie_mensile AS (
    SELECT 
        substr(data, 1, 7) AS periodo,
        SUM(CASE WHEN tipologia = 'entrata' THEN importo ELSE 0.0 END) AS entrate,
        SUM(CASE WHEN tipologia = 'spesa' THEN importo ELSE 0.0 END) AS spese
    FROM transazioni
    GROUP BY substr(data, 1, 7)
)
SELECT 
    periodo,
    ROUND(entrate, 2) AS entrate_mensili,
    ROUND(spese, 2) AS spese_mensili,
    ROUND(entrate - spese, 2) AS margine_operativo_netto,
    ROUND(AVG(entrate) OVER (ORDER BY periodo ASC ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 2) AS entrate_rolling_3m,
    ROUND(AVG(entrate) OVER (ORDER BY periodo ASC ROWS BETWEEN 11 PRECEDING AND CURRENT ROW), 2) AS entrate_rolling_12m,
    ROUND(AVG(spese) OVER (ORDER BY periodo ASC ROWS BETWEEN 11 PRECEDING AND CURRENT ROW), 2) AS spese_rolling_12m,
    ROUND(
        (AVG(entrate) OVER (ORDER BY periodo ASC ROWS BETWEEN 11 PRECEDING AND CURRENT ROW)) -
        (AVG(spese) OVER (ORDER BY periodo ASC ROWS BETWEEN 11 PRECEDING AND CURRENT ROW)), 
        2
    ) AS wealth_wedge_12m
FROM serie_mensile
ORDER BY periodo DESC;

-- 12. Tabelle Automazione Entrate e Uscite Ricorrenti (Coda di Approvazione)
CREATE TABLE IF NOT EXISTS ricorrenze (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    tipologia TEXT NOT NULL CHECK (tipologia IN ('spesa', 'entrata')),
    importo REAL NOT NULL CHECK (importo > 0),
    conto_id INTEGER NOT NULL REFERENCES conti(id) ON DELETE RESTRICT,
    categoria_id INTEGER REFERENCES categorie(id) ON DELETE RESTRICT,
    sorgente_id INTEGER REFERENCES sorgenti_entrate(id) ON DELETE SET NULL,
    descrizione TEXT NOT NULL DEFAULT '',
    frequenza TEXT NOT NULL DEFAULT 'mensile' CHECK (frequenza IN ('settimanale', 'mensile', 'trimestrale', 'annuale')),
    giorno_ancora INTEGER NOT NULL CHECK (giorno_ancora BETWEEN 1 AND 31),
    data_inizio TEXT NOT NULL,
    prossima_data TEXT NOT NULL,
    data_fine TEXT,
    stato TEXT NOT NULL DEFAULT 'attiva' CHECK (stato IN ('attiva', 'pausa', 'terminata')),
    importo_variabile INTEGER NOT NULL DEFAULT 0 CHECK (importo_variabile IN (0, 1)),
    origin_key TEXT UNIQUE,
    terminata_il TEXT,
    creato_il TEXT DEFAULT (datetime('now', 'localtime')),
    CHECK (
        (tipologia = 'spesa' AND categoria_id IS NOT NULL) OR
        (tipologia = 'entrata' AND categoria_id IS NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_ricorrenze_stato_data ON ricorrenze(stato, prossima_data);

CREATE TABLE IF NOT EXISTS occorrenze_ricorrenti (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ricorrenza_id INTEGER NOT NULL REFERENCES ricorrenze(id) ON DELETE CASCADE,
    data_prevista TEXT NOT NULL,
    data_effettiva TEXT NOT NULL,
    tipologia TEXT NOT NULL CHECK (tipologia IN ('spesa', 'entrata')),
    importo REAL NOT NULL CHECK (importo > 0),
    conto_id INTEGER NOT NULL REFERENCES conti(id) ON DELETE RESTRICT,
    categoria_id INTEGER REFERENCES categorie(id) ON DELETE RESTRICT,
    sorgente_id INTEGER REFERENCES sorgenti_entrate(id) ON DELETE SET NULL,
    descrizione TEXT NOT NULL DEFAULT '',
    stato TEXT NOT NULL DEFAULT 'pending' CHECK (stato IN ('pending', 'confermata', 'saltata', 'negata')),
    transazione_id INTEGER REFERENCES transazioni(id) ON DELETE SET NULL,
    gestita_il TEXT,
    creato_il TEXT DEFAULT (datetime('now', 'localtime')),
    UNIQUE(ricorrenza_id, data_prevista),
    CHECK (
        (tipologia = 'spesa' AND categoria_id IS NOT NULL) OR
        (tipologia = 'entrata' AND categoria_id IS NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_occorrenze_stato_data ON occorrenze_ricorrenti(stato, data_effettiva ASC);
