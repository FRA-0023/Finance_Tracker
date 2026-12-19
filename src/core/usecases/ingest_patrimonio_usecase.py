"""
Caso d'uso per l'ingestione dei dati patrimoniali dal foglio 'Patrimonio' di Excel.
Estrae le disponibilita liquide, le immobilizzazioni materiali e quelle finanziarie,
persistendole nella tabella saldi_patrimonio_annuali per calibrare liquidita e patrimonio netto.
"""

from dataclasses import dataclass, field
from datetime import date
import io
from pathlib import Path
from typing import Dict, List, Optional

import openpyxl
import msoffcrypto

from src.core.ports.patrimonio_repository import IPatrimonioRepository, SaldoPatrimonialeRecord
from src.core.ports.vault_port import IVaultPort


@dataclass
class RecordPatrimoniale:
    anno: int
    sezione: str
    voce: str
    importo: float
    data_rilevazione: str
    source_file: str


@dataclass
class IngestPatrimonioResult:
    anni_rilevati: List[int] = field(default_factory=list)
    record_inseriti: int = 0
    liquidita_per_anno: Dict[int, float] = field(default_factory=dict)
    materiali_per_anno: Dict[int, float] = field(default_factory=dict)
    finanziari_per_anno: Dict[int, float] = field(default_factory=dict)
    errori: List[str] = field(default_factory=list)


class IngestPatrimonioUseCase:
    """
    Coordina la decifratura e il parsing dello Stato Patrimoniale Excel.
    Aggiorna la tabella saldi_patrimonio_annuali tramite IPatrimonioRepository.
    """

    def __init__(
        self,
        patrimonio_repo: IPatrimonioRepository,
        vault_adapter: Optional[IVaultPort] = None,
        default_file_path: Optional[Path] = None,
        fallback_file_path: Optional[Path] = None,
    ):
        self.patrimonio_repo = patrimonio_repo
        self.vault_adapter = vault_adapter
        self.default_file_path = default_file_path
        self.fallback_file_path = fallback_file_path

    def _get_decrypted_stream(
        self,
        file_path: Path,
        password: Optional[str] = None,
        cred_target: str = "FinanceTracker_MasterPassphrase",
    ) -> io.BytesIO:
        with open(file_path, "rb") as f:
            file_obj = msoffcrypto.OfficeFile(f)
            if not file_obj.is_encrypted():
                f.seek(0)
                return io.BytesIO(f.read())

            pwd = password
            if not pwd and self.vault_adapter:
                pwd = self.vault_adapter.get_secret(cred_target)

            if not pwd:
                raise ValueError("Il file Excel e' cifrato e non e' stata reperita alcuna password valida.")

            file_obj.load_key(password=pwd)
            decrypted = io.BytesIO()
            file_obj.decrypt(decrypted)
            decrypted.seek(0)
            return decrypted

    def execute(
        self,
        file_path: Optional[Path] = None,
        password: Optional[str] = None,
    ) -> IngestPatrimonioResult:
        result = IngestPatrimonioResult()

        target_file = file_path or self.default_file_path
        if target_file is None or not target_file.exists():
            target_file = self.fallback_file_path

        if target_file is None or not target_file.exists():
            result.errori.append(f"File Excel non trovato: {target_file}")
            return result

        try:
            stream = self._get_decrypted_stream(target_file, password=password)
            wb = openpyxl.load_workbook(stream, data_only=True)
        except Exception as e:
            result.errori.append(f"Errore durante l'apertura del file Excel: {e}")
            return result

        if "Patrimonio" not in wb.sheetnames:
            result.errori.append("Foglio 'Patrimonio' non presente nella cartella di lavoro.")
            return result

        ws = wb["Patrimonio"]

        # Identificazione dinamica delle colonne per anno in riga 3
        years_map: Dict[int, int] = {}
        for c in range(3, ws.max_column + 1):
            val = ws.cell(row=3, column=c).value
            if isinstance(val, int) and 2000 <= val <= 2100:
                years_map[c] = val
            elif isinstance(val, str) and val.strip().isdigit():
                yr = int(val.strip())
                if 2000 <= yr <= 2100:
                    years_map[c] = yr

        if not years_map:
            result.errori.append("Nessun esercizio valido individuato nella riga d'intestazione.")
            return result

        result.anni_rilevati = sorted(list(set(years_map.values())))

        sections_spec = [
            {
                "sezione": "immobilizzazioni_materiali",
                "start_row": 19,
                "end_row": 39,
                "skip_prefixes": ["totale", "ii-immobilizzazioni", "altri beni", "attrezzature"],
            },
            {
                "sezione": "immobilizzazioni_finanziarie",
                "start_row": 46,
                "end_row": 51,
                "skip_prefixes": ["totale", "iii-immobilizzazioni", "3. titoli", "4. strumenti"],
            },
            {
                "sezione": "disponibilita_liquide",
                "start_row": 58,
                "end_row": 67,
                "skip_prefixes": ["totale", "disponibilit", "4. disponibilita"],
            },
        ]

        extracted_records: List[RecordPatrimoniale] = []

        for spec in sections_spec:
            sez = str(spec["sezione"])
            start_row = int(spec["start_row"])  # type: ignore[call-overload]
            end_row = int(spec["end_row"])  # type: ignore[call-overload]
            skip_prefixes: List[str] = spec["skip_prefixes"]  # type: ignore[assignment]
            for r in range(start_row, end_row + 1):
                name_val = ws.cell(row=r, column=2).value
                if not name_val:
                    continue
                name_str = str(name_val).strip()
                lower_name = name_str.lower()

                # Esclusione delle righe di totale intermedio per evitare duplicazioni contabili
                if any(lower_name.startswith(pfx) for pfx in skip_prefixes):
                    continue

                for col_idx, anno in years_map.items():
                    val = ws.cell(row=r, column=col_idx).value
                    try:
                        amt = float(val) if val is not None else 0.0
                    except (ValueError, TypeError):
                        amt = 0.0

                    current_yr = date.today().year
                    if int(anno) == current_yr:
                        data_ril = date.today().strftime("%Y-%m-%d")
                    else:
                        data_ril = f"{anno}-12-31"
                    extracted_records.append(
                        RecordPatrimoniale(
                            anno=anno,
                            sezione=sez,
                            voce=name_str,
                            importo=amt,
                            data_rilevazione=data_ril,
                            source_file=target_file.name,
                        )
                    )

        repo_records = [
            SaldoPatrimonialeRecord(
                anno=rec.anno,
                sezione=rec.sezione,
                voce=rec.voce,
                importo=rec.importo,
                data_rilevazione=rec.data_rilevazione,
                source_file=rec.source_file,
            )
            for rec in extracted_records
        ]
        count, liq_map, mat_map, fin_map = self.patrimonio_repo.upsert_annual_balances(
            repo_records, result.anni_rilevati
        )
        result.record_inseriti = count
        result.liquidita_per_anno = liq_map
        result.materiali_per_anno = mat_map
        result.finanziari_per_anno = fin_map

        return result
