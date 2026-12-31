"""
Caso d'uso per l'inserimento rapido deterministico di transazioni quotidiane.
Estrae i campi contabili dal testo, valida i vincoli e calcola l'hash univoco.
"""

import hashlib
import re
from datetime import datetime, date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from src.core.domain.models import Transazione, TipologiaMovimento
from src.core.domain.exceptions import (
    InvalidAmountError,
    AccountNotFoundError,
    DuplicateTransactionError,
    ValidationError,
)
from src.core.ports.transaction_repository import ITransactionRepository
from src.core.ports.account_repository import IAccountRepository

CATEGORY_KEYWORDS = {
    "cibo": [
        "cibo", "alimentari", "supermercato", "pranzo", "cena", "ristorante",
        "pizzeria", "bar", "caffe", "colazione", "spesa", "esselunga", "coop", "conad", "lidl", "pizza"
    ],
    "carburante": ["benzina", "gasolio", "diesel", "carburante", "rifornimento", "metano", "gpl", "eni", "q8"],
    "casa": ["affitto", "bolletta", "luce", "gas", "condominio", "wifi", "internet", "utenze"],
    "poste": ["poste", "bollettino", "spedizione", "pacco", "francobollo"],
    "salute": ["farmacia", "medico", "visita", "dentista", "salute", "farmaco", "medicine", "ticket"],
    "barbiere": ["barbiere", "parrucchiere", "taglio", "capelli"],
    "vestiti": ["vestiti", "abbigliamento", "scarpe", "pantaloni", "maglia", "camicia", "giacca", "vestito"],
    "libri": ["libro", "libri", "libreria", "fumetto", "manga", "saggio"],
    "tecnologia": ["tecnologia", "hardware", "software", "mouse", "tastiera", "cavo", "elettronica", "pc", "monitor"],
    "cartoleria": ["cartoleria", "cancelleria", "quaderno", "penna", "fogli", "stampa"],
    "svago": ["cinema", "film", "concerto", "teatro", "gioco", "svago", "aperitivo", "festa", "birra"],
    "viaggi": ["treno", "aereo", "volo", "hotel", "albergo", "vacanza", "viaggio", "ostello", "biglietto"],
    "tasse/commissioni": ["tassa", "tasse", "commissione", "commissioni", "bollo", "imposta", "fee", "fees", "multa", "bollettino", "contrassegno"],
    "altro": ["altro", "varie"]
}

DAYS_OF_WEEK = {
    "lunedi": 0, "lunedì": 0,
    "martedi": 1, "martedì": 1,
    "mercoledi": 2, "mercoledì": 2,
    "giovedi": 3, "giovedì": 3,
    "venerdi": 4, "venerdì": 4,
    "sabato": 5,
    "domenica": 6,
}


class RecordQuickEntryUseCase:
    def __init__(self, tx_repo: ITransactionRepository, account_repo: IAccountRepository):
        self.tx_repo = tx_repo
        self.account_repo = account_repo

    def execute(self, text: str, account_name: str = "Conto Principale") -> Transazione:
        clean_text = text.strip()
        lower_text = clean_text.lower()

        # Estrae eventuali date esplicite prima dell'importo per evitare che anno o giorno vengano letti come cifra monetaria
        today = date.today()
        explicit_date_val: Optional[str] = None
        text_for_amount = lower_text

        iso_match = re.search(r"\b(\d{4})[/-](\d{1,2})[/-](\d{1,2})\b", clean_text)
        if iso_match:
            y, m, d = int(iso_match.group(1)), int(iso_match.group(2)), int(iso_match.group(3))
            try:
                explicit_date_val = date(y, m, d).strftime("%Y-%m-%d")
            except ValueError as err:
                raise ValidationError(f"Data non valida: giorno o mese inesistente ({clean_text}).") from err
            text_for_amount = lower_text[:iso_match.start()] + " " + lower_text[iso_match.end():]
        else:
            date_match = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}))?\b", clean_text)
            if date_match:
                d = int(date_match.group(1))
                m = int(date_match.group(2))
                y = int(date_match.group(3)) if date_match.group(3) else today.year
                try:
                    explicit_date_val = date(y, m, d).strftime("%Y-%m-%d")
                except ValueError as err:
                    raise ValidationError(f"Data non valida: giorno o mese inesistente ({clean_text}).") from err
                text_for_amount = lower_text[:date_match.start()] + " " + lower_text[date_match.end():]

        # 1. Riconoscimento Importo (con segno facoltativo e separatore migliaia italiano)
        amount_match = re.search(
            r"([+-]?\d{1,3}(?:\.\d{3})+,\d{1,2}|[+-]?\d+[\.,]\d{1,2}|[+-]?\d+)\s*(?:€|eur)?\b",
            text_for_amount,
        )
        if not amount_match:
            raise InvalidAmountError("Nessun importo monetario valido rilevato nella frase.")

        raw_amt_str = amount_match.group(1)
        if "," in raw_amt_str and "." in raw_amt_str:
            raw_amt_str = raw_amt_str.replace(".", "").replace(",", ".")
        else:
            raw_amt_str = raw_amt_str.replace(",", ".")
        importo_dec = Decimal(raw_amt_str).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if importo_dec == Decimal("0.00"):
            raise InvalidAmountError("L'importo della transazione non puo essere pari a zero.")
        if abs(importo_dec) > Decimal("1000000.00"):
            raise ValidationError(f"Importo fuori scala o non plausibile ({importo_dec:,.2f} €).")

        remainder = text_for_amount[:amount_match.start()] + " " + text_for_amount[amount_match.end():]
        words = re.findall(r"\b[\w'’\-]+\b", remainder)

        # 2. Riconoscimento Data
        data_val = explicit_date_val or today.strftime("%Y-%m-%d")

        if explicit_date_val is None:
            if "ieri" in words:
                data_val = (today - timedelta(days=1)).strftime("%Y-%m-%d")
                words = [w for w in words if w != "ieri"]
            elif any(w in ("altroieri", "l'altroieri") for w in words) or "l'altro ieri" in remainder:
                data_val = (today - timedelta(days=2)).strftime("%Y-%m-%d")
                words = [w for w in words if w not in ("altroieri", "l'altroieri", "altro", "ieri")]
            elif "oggi" in words:
                data_val = today.strftime("%Y-%m-%d")
                words = [w for w in words if w != "oggi"]
            else:
                matched_day = None
                for w in words:
                    if w in DAYS_OF_WEEK:
                        matched_day = DAYS_OF_WEEK[w]
                        words = [x for x in words if x != w]
                        break

                if matched_day is not None:
                    current_day = today.weekday()
                    days_ago = (current_day - matched_day) % 7
                    if days_ago == 0:
                        days_ago = 7
                    data_val = (today - timedelta(days=days_ago)).strftime("%Y-%m-%d")

        # Verifica di congruenza temporale della data
        try:
            tx_date = date.fromisoformat(data_val)
        except Exception as err:
            raise ValidationError(f"Formato data non valido: {data_val}") from err

        if tx_date > date.today() + timedelta(days=1):
            raise ValidationError(f"Data futura non consentita: {data_val}.")
        if tx_date < date(2000, 1, 1):
            raise ValidationError(f"Data antecedente all'anno 2000 non consentita: {data_val}.")

        # 3. Riconoscimento Tipologia
        tipologia = TipologiaMovimento.SPESA
        credit_keywords = ["prest", "credit", "anticip"]
        refund_keywords = ["restitu", "rimbors", "rientr"]
        income_keywords = ["entrat", "stipend", "ricevut", "accredit", "incass", "bonifico"]
        invest_keywords = ["invest", "etf", "azion", "pac", "btp", "fondo"]
        charity_keywords = ["donazion", "regal", "benefic"]
        # I confini di parola evitano che parole comuni come 'espresso' o 'ingresso' attivino 'reso'
        is_storno = bool(re.search(r"\b(?:reso|storno|reso spesa|storno spesa|restituzione merce)\b", remainder))

        if any(any(w.startswith(p) for p in credit_keywords) for w in words):
            tipologia = TipologiaMovimento.CREDITO
        elif any(any(w.startswith(p) for p in refund_keywords) for w in words) and not is_storno:
            tipologia = TipologiaMovimento.RIMBORSO_CREDITO
        elif any(any(w.startswith(p) for p in income_keywords) for w in words):
            tipologia = TipologiaMovimento.ENTRATA
        elif any(any(w.startswith(p) for p in invest_keywords) for w in words):
            tipologia = TipologiaMovimento.INVESTIMENTO
        elif any(any(w.startswith(p) for p in charity_keywords) for w in words):
            tipologia = TipologiaMovimento.BENEFICIENZA

        # Tipologie e importo guidano il parsing: i movimenti di storno conservano tipologia 'spesa' con segno negativo
        # per compensare la categoria originaria nelle aggregazioni senza falsare le entrate
        if is_storno and tipologia == TipologiaMovimento.SPESA:
            importo_dec = -abs(importo_dec)

        # 4. Riconoscimento Categoria o Controparte
        categories_map = self.account_repo.get_categories_map()
        categoria_id: Optional[int] = None
        controparte: Optional[str] = None

        if tipologia == TipologiaMovimento.SPESA:
            matched_cat_name = "altro"
            for cat_name, keywords in CATEGORY_KEYWORDS.items():
                if any(k in words for k in keywords):
                    matched_cat_name = cat_name
                    break
            categoria_id = categories_map.get(matched_cat_name, categories_map.get("altro"))

        elif tipologia in (TipologiaMovimento.CREDITO, TipologiaMovimento.RIMBORSO_CREDITO):
            match_verso = re.search(r"\b(?:a|verso|da|per)\s+([A-Za-z]+)\b", clean_text, re.IGNORECASE)
            if match_verso:
                controparte = match_verso.group(1).strip().capitalize()
            else:
                reserved = {
                    "prestato", "prestito", "credito", "anticipato", "euro", "ieri", "oggi",
                    "altroieri", "rimborso", "restituzione", "rientro", "eur"
                }
                cand = [w.capitalize() for w in words if w.lower() not in reserved and len(w) > 2]
                controparte = cand[0] if cand else "Non specificata"

        # 5. Riconoscimento Conto
        conto_id = self.account_repo.get_account_id_by_name(account_name)
        if re.search(r"\b(?:contanti|cassa|portafoglio)\b", remainder):
            c_cand = self.account_repo.get_account_id_by_name("Portafoglio Contanti")
            if c_cand:
                conto_id = c_cand
        elif re.search(r"\b(?:investimenti|broker|etf|pac)\b", remainder):
            c_cand = self.account_repo.get_account_id_by_name("Conto Investimenti")
            if c_cand:
                conto_id = c_cand

        if not conto_id:
            raise AccountNotFoundError(f"Conto finanziario '{account_name}' non trovato.")

        created_at_iso = datetime.now().isoformat()
        # Hash calcolato sui soli attributi contabili (escluso created_at_iso) per bloccare re-inserimenti identici tra sessioni diverse
        hash_payload = f"quick|{data_val}|{tipologia.value}|{float(importo_dec):.2f}|{conto_id}|{categoria_id}|{controparte or ''}|{clean_text}"
        source_hash = hashlib.sha256(hash_payload.encode("utf-8")).hexdigest()

        # Primo filtro O(1) su chiave crittografica; secondo filtro semantico per catturare varianti testuali sullo stesso importo e conto
        existing_tx = self.tx_repo.get_by_hash(source_hash)
        if existing_tx:
            raise DuplicateTransactionError(
                f"Transazione identica già registrata il {existing_tx.data} per {float(existing_tx.importo):.2f} € (ID {existing_tx.id})."
            )

        dup_id = self.tx_repo.find_duplicate_transaction(
            data=data_val,
            tipologia=tipologia.value,
            importo=importo_dec,
            conto_id=conto_id,
            categoria_id=categoria_id,
            controparte=controparte,
        )
        if dup_id:
            raise DuplicateTransactionError(
                f"Transazione equivalente già registrata nel database il {data_val} per {float(importo_dec):.2f} € (ID {dup_id})."
            )

        tx = Transazione(
            id=None,
            data=data_val,
            tipologia=tipologia,
            importo=importo_dec,
            conto_id=conto_id,
            categoria_id=categoria_id,
            controparte=controparte,
            credito_origine_id=None,
            descrizione=clean_text,
            source_hash=source_hash,
            creato_il=created_at_iso,
        )

        assigned_id = self.tx_repo.add(tx)
        return Transazione(
            id=assigned_id,
            data=tx.data,
            tipologia=tx.tipologia,
            importo=tx.importo,
            conto_id=tx.conto_id,
            categoria_id=tx.categoria_id,
            controparte=tx.controparte,
            credito_origine_id=tx.credito_origine_id,
            descrizione=tx.descrizione,
            source_hash=tx.source_hash,
            creato_il=tx.creato_il,
        )
