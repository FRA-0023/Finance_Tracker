"""
Entita e Value Objects del dominio contabile e finanziario.
Definisce le strutture dati immutabili e la validazione dei vincoli relazionali di dominio.
"""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Optional, List, Dict, Any

from src.core.domain.exceptions import InvalidAmountError, RelationalConstraintError


class TipologiaMovimento(str, Enum):
    SPESA = "spesa"
    ENTRATA = "entrata"
    INVESTIMENTO = "investimento"
    BENEFICIENZA = "beneficienza"
    CREDITO = "credito"
    RIMBORSO_CREDITO = "rimborso_credito"
    # Estensioni future per passivita
    DEBITO = "debito"
    RIMBORSO_DEBITO = "rimborso_debito"


@dataclass(frozen=True)
class Categoria:
    id: int
    nome: str
    macrocategoria: str
    attiva: bool = True


@dataclass(frozen=True)
class Conto:
    id: int
    nome: str
    istituto: str
    valuta: str = "EUR"
    saldo_iniziale: Decimal = Decimal("0.00")
    attivo: bool = True


@dataclass(frozen=True)
class Transazione:
    id: Optional[int]
    data: str # ISO 8601: YYYY-MM-DD
    tipologia: TipologiaMovimento
    importo: Decimal
    conto_id: int
    categoria_id: Optional[int] = None
    controparte: Optional[str] = None
    credito_origine_id: Optional[int] = None
    descrizione: str = ""
    source_hash: Optional[str] = None
    creato_il: Optional[str] = None

    def __post_init__(self):
        # 1. Vincolo di importo non nullo
        if self.importo == Decimal("0.00") or self.importo == 0:
            raise InvalidAmountError("L'importo della transazione non puo essere pari a zero.")

        # 2. Vincolo di categoria condizionale: obbligatoria solo per spese
        if self.tipologia == TipologiaMovimento.SPESA and self.categoria_id is None:
            raise RelationalConstraintError("Le transazioni di spesa richiedono obbligatoriamente una categoria.")
        if self.tipologia != TipologiaMovimento.SPESA and self.categoria_id is not None:
            raise RelationalConstraintError("Solo le transazioni di spesa possono avere una categoria associata.")

        # 3. Vincolo di controparte: obbligatoria solo per crediti e rimborsi
        if self.tipologia in (TipologiaMovimento.CREDITO, TipologiaMovimento.RIMBORSO_CREDITO):
            if not self.controparte or not self.controparte.strip():
                raise RelationalConstraintError("Crediti e rimborsi richiedono l'indicazione della controparte.")
        else:
            if self.controparte is not None:
                raise RelationalConstraintError("La controparte e riservata esclusivamente a crediti e rimborsi.")

        # 4. Vincolo credito origine: valido solo per rimborsi
        if self.tipologia != TipologiaMovimento.RIMBORSO_CREDITO and self.credito_origine_id is not None:
            raise RelationalConstraintError("Il credito di origine puo essere collegato solo a rimborsi di credito.")


@dataclass
class PosizioneCredito:
    credito_id: int
    data_erogazione: str
    controparte: str
    importo_erogato: Decimal
    totale_rimborsato: Decimal
    debito_residuo: Decimal
    stato: str
    ultima_data_rimborso: Optional[str] = None
    descrizione: str = ""


@dataclass
class MatchFifo:
    rimborso_id: int
    data: str
    importo: Decimal
    target_credito_id: Optional[int]
    categoria_match: str # ESATTO, PARZIALE, CUMULATIVO
    dettagli: List[Any]


@dataclass
class AuditReport:
    totale_transazioni: int
    totale_hash_distinti: int
    integrita_hash_ok: bool
    data_inizio: str
    data_fine: str
    transazioni_zero: int
    spese_senza_categoria: int
    non_spese_con_categoria: int
    crediti_senza_controparte: int
    bilancio_per_anno: List[Dict[str, Any]]
    crediti_per_controparte: List[Dict[str, Any]]


class TipoOperazioneInvestimento(str, Enum):
    ACQUISTO = "acquisto"
    VENDITA = "vendita"
    DIVIDENDO = "dividendo"
    DEPOSITO = "deposito"


@dataclass(frozen=True)
class StrumentoFinanziario:
    id: Optional[int]
    ticker: str
    nome: str
    isin: Optional[str] = None
    asset_class: str = "Azionario"
    attivo: bool = True
    creato_il: Optional[str] = None


@dataclass(frozen=True)
class OperazioneInvestimento:
    id: Optional[int]
    strumento_id: int
    data: str # YYYY-MM-DD
    tipo_operazione: TipoOperazioneInvestimento
    quote: Decimal
    prezzo_unitario: Decimal
    totale: Decimal
    commissioni: Decimal = Decimal("0.00")
    transazione_id: Optional[int] = None
    note: Optional[str] = None
    source_hash: Optional[str] = None
    creato_il: Optional[str] = None


@dataclass
class SnapshotPatrimoniale:
    periodo: str # YYYY o YYYY-MM
    liquidita: Decimal
    investimenti: Decimal
    investimenti_materiali: Decimal = Decimal("0.00")
    crediti_attivi: Decimal = Decimal("0.00")
    debiti_passivi: Decimal = Decimal("0.00")
    patrimonio_netto: Decimal = Decimal("0.00")


@dataclass
class SintesiPatrimonioAttuale:
    anno_riferimento: str
    liquidita_attuale: Decimal
    investimenti_totali: Decimal
    investimenti_materiali: Decimal = Decimal("0.00")
    crediti_attivi_residui: Decimal = Decimal("0.00")
    debiti_passivi_residui: Decimal = Decimal("0.00")
    patrimonio_netto_totale: Decimal = Decimal("0.00")
    incidenza_liquidita_pct: Decimal = Decimal("0.0")
    incidenza_investimenti_pct: Decimal = Decimal("0.0")
    incidenza_materiali_pct: Decimal = Decimal("0.0")
    incidenza_crediti_pct: Decimal = Decimal("0.0")
    strumenti_in_portafoglio: Optional[List[Dict[str, Any]]] = None
    investimenti_costo: Optional[Decimal] = None
    investimenti_valore_mercato: Optional[Decimal] = None
    plusvalenza_investimenti: Optional[Decimal] = None
    rendimento_investimenti_pct: Optional[Decimal] = None
    dividendi_totali: Optional[Decimal] = None
    total_return_investimenti: Optional[Decimal] = None
    total_return_investimenti_pct: Optional[Decimal] = None


class NaturaEntrata(str, Enum):
    RICORRENTE = "ricorrente"
    UNA_TANTUM = "una_tantum"
    CAPITALE = "capitale"


class CanaleEntrata(str, Enum):
    LAVORO_DIPENDENTE = "lavoro_dipendente"
    CONSULENZA_PROGETTI = "consulenza_progetti"
    INVESTIMENTI = "investimenti"
    SIDE_BUSINESS = "side_business"
    BORSE_STUDIO = "borse_studio"
    TRASFERIMENTI_FAMILIARI = "trasferimenti_familiari"
    STRAORDINARIE = "straordinarie"


@dataclass(frozen=True)
class SorgenteEntrata:
    id: int
    nome: str
    natura: NaturaEntrata
    canale: CanaleEntrata
    controparte_principale: Optional[str] = None
    attiva: bool = True
    note: Optional[str] = None


@dataclass(frozen=True)
class EntrataDettaglio:
    transazione_id: int
    sorgente_id: int
    progetto_commessa: Optional[str] = None
    ore_stimate: Optional[Decimal] = None
    tasso_orario_calcolato: Optional[Decimal] = None


class FrequenzaRicorrenza(str, Enum):
    SETTIMANALE = "settimanale"
    MENSILE = "mensile"
    TRIMESTRALE = "trimestrale"
    ANNUALE = "annuale"


class StatoRicorrenza(str, Enum):
    ATTIVA = "attiva"
    PAUSA = "pausa"
    TERMINATA = "terminata"


class StatoOccorrenza(str, Enum):
    PENDING = "pending"
    CONFERMATA = "confermata"
    SALTATA = "saltata"
    NEGATA = "negata"


@dataclass(frozen=True)
class Ricorrenza:
    id: Optional[int]
    nome: str
    tipologia: TipologiaMovimento
    importo: Decimal
    conto_id: int
    categoria_id: Optional[int] = None
    sorgente_id: Optional[int] = None
    descrizione: str = ""
    frequenza: FrequenzaRicorrenza = FrequenzaRicorrenza.MENSILE
    giorno_ancora: int = 1
    data_inizio: str = ""
    prossima_data: str = ""
    data_fine: Optional[str] = None
    stato: StatoRicorrenza = StatoRicorrenza.ATTIVA
    importo_variabile: bool = False
    origin_key: Optional[str] = None
    terminata_il: Optional[str] = None
    creato_il: Optional[str] = None

    def __post_init__(self):
        if not self.nome or not self.nome.strip():
            raise RelationalConstraintError("Il nome della ricorrenza e obbligatorio.")
        if self.tipologia not in (TipologiaMovimento.SPESA, TipologiaMovimento.ENTRATA):
            raise RelationalConstraintError("Le ricorrenze supportano esclusivamente entrate e spese ordinarie.")
        if self.importo <= Decimal("0.00"):
            raise InvalidAmountError("L'importo della ricorrenza deve essere strettamente positivo.")
        if self.tipologia == TipologiaMovimento.SPESA and self.categoria_id is None:
            raise RelationalConstraintError("Le spese ricorrenti richiedono una categoria.")
        if self.tipologia == TipologiaMovimento.ENTRATA and self.categoria_id is not None:
            raise RelationalConstraintError("Le entrate ricorrenti non possono avere una categoria spesa.")
        if not (1 <= self.giorno_ancora <= 31):
            raise RelationalConstraintError("Il giorno ancora deve essere compreso tra 1 e 31.")


@dataclass(frozen=True)
class OccorrenzaRicorrente:
    id: Optional[int]
    ricorrenza_id: int
    data_prevista: str
    data_effettiva: str
    tipologia: TipologiaMovimento
    importo: Decimal
    conto_id: int
    categoria_id: Optional[int] = None
    sorgente_id: Optional[int] = None
    descrizione: str = ""
    stato: StatoOccorrenza = StatoOccorrenza.PENDING
    transazione_id: Optional[int] = None
    gestita_il: Optional[str] = None
    creato_il: Optional[str] = None
    nome_ricorrenza: Optional[str] = None
    frequenza: Optional[str] = None
    conto_nome: Optional[str] = None
    categoria_nome: Optional[str] = None
    sorgente_nome: Optional[str] = None
    importo_variabile: bool = False
