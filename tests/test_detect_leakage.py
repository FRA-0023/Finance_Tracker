"""
Test unitari per il motore di audit contratti, micro-uscite e qualità contabile.
"""

import pandas as pd
import pytest
from src.core.usecases.detect_leakage_usecase import DetectLeakageUseCase


@pytest.fixture
def sample_tx_df():
    data = [
        # Contratti reali
        {"id": 1, "data": "2026-10-02", "importo": 400.0, "tipologia": "spesa", "categoria": "Casa", "macrocategoria": "Spese Fisse", "descrizione": "Affitto Appartamento"},
        {"id": 2, "data": "2026-11-02", "importo": 400.0, "tipologia": "spesa", "categoria": "Casa", "macrocategoria": "Spese Fisse", "descrizione": "Affitto Appartamento Novembre"},
        {"id": 3, "data": "2026-11-11", "importo": 5.49, "tipologia": "spesa", "categoria": "Tecnologia", "macrocategoria": "Strumenti", "descrizione": "Google ONE PRO Novembre"},
        {"id": 4, "data": "2024-06-27", "importo": 6.0, "tipologia": "spesa", "categoria": "Svago", "macrocategoria": "Tempo Libero", "descrizione": "Netflix"},

        # Micro-spese quotidiane (non sono abbonamenti)
        {"id": 5, "data": "2026-11-04", "importo": 1.5, "tipologia": "spesa", "categoria": "Cibo", "macrocategoria": "Necessità", "descrizione": "Caffè espresso"},
        {"id": 6, "data": "2026-11-05", "importo": 1.5, "tipologia": "spesa", "categoria": "Cibo", "macrocategoria": "Necessità", "descrizione": "Caffè espresso"},
        {"id": 7, "data": "2026-11-06", "importo": 2.5, "tipologia": "spesa", "categoria": "Cibo", "macrocategoria": "Necessità", "descrizione": "Panino"},

        # Spesa generica in categoria 'Altro' con parola chiave riconoscibile
        {"id": 8, "data": "2026-11-08", "importo": 35.0, "tipologia": "spesa", "categoria": "Altro", "macrocategoria": "Varie", "descrizione": "Biglietto treno"},

        # Spesa normale
        {"id": 9, "data": "2026-11-09", "importo": 32.0, "tipologia": "spesa", "categoria": "Cibo", "macrocategoria": "Necessità", "descrizione": "Spesa supermercato"},
    ]
    return pd.DataFrame(data)


def test_detect_leakage_empty():
    usecase = DetectLeakageUseCase()
    summary = usecase.execute(pd.DataFrame())
    assert summary.conteggio_spese_periodo == 0
    assert summary.totale_spese_periodo == 0.0
    assert len(summary.contratti) == 0


def test_audit_contracts_separation(sample_tx_df):
    usecase = DetectLeakageUseCase()
    summary = usecase.execute(sample_tx_df, df_all=sample_tx_df)

    attivi = [c for c in summary.contratti if c.is_active]
    cessati = [c for c in summary.contratti if not c.is_active]

    nomi_attivi = [c.nome_servizio for c in attivi]
    assert "Affitto / Alloggio" in nomi_attivi
    assert "Google One Cloud" in nomi_attivi

    nomi_cessati = [c.nome_servizio for c in cessati]
    assert "Netflix" in nomi_cessati

    # Biglietto treno, caffè e spesa non devono MAI comparire come contratti/abbonamenti
    tutti_i_nomi = [c.nome_servizio for c in summary.contratti]
    assert "Caffè" not in tutti_i_nomi
    assert "Biglietto Treno" not in tutti_i_nomi


def test_audit_micro_spending_scoped(sample_tx_df):
    usecase = DetectLeakageUseCase(micro_threshold=10.0)
    summary = usecase.execute(sample_tx_df, df_all=sample_tx_df)

    assert summary.conteggio_micro_spese > 0
    nuclei = [m.nucleo for m in summary.micro_spese]
    assert any("Caffè" in n or "Caffe" in n for n in nuclei)


def test_structural_cost_drift(sample_tx_df):
    usecase = DetectLeakageUseCase()
    summary = usecase.execute(sample_tx_df, df_all=sample_tx_df, target_month="2026-11")

    drift_casa = next((d for d in summary.drifts if d.categoria == "Casa"), None)
    assert drift_casa is not None
    assert drift_casa.is_costo_strutturale is True
    assert drift_casa.stato_variazione == "STRUTTURALE"


def test_unclassified_category_other(sample_tx_df):
    usecase = DetectLeakageUseCase()
    summary = usecase.execute(sample_tx_df, df_all=sample_tx_df)

    assert summary.conteggio_voci_da_riclassificare == 1
    item = summary.voci_da_riclassificare[0]
    assert item.categoria_attuale == "Altro"
    assert item.categoria_consigliata == "Trasporto"
