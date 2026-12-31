"""
Funzioni pure di parsing per importi, date e intestazioni di colonna dei file degli intermediari.
"""

import math
import re
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, List, Optional

import pandas as pd


def parse_decimal(val: Any) -> Optional[Decimal]:
    if val is None or isinstance(val, bool) or pd.isna(val):
        return None
    if isinstance(val, (int, float)):
        if isinstance(val, float) and not math.isfinite(val):
            return None
        return Decimal(str(val)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

    s = str(val).strip().replace("€", "").replace("$", "").replace("£", "").strip()
    if not s or s.lower() == "nan":
        return None

    # Gestione separatori italiani (1.234,56) e anglosassoni (1,234.56)
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")

    clean_str = re.sub(r"[^\d.-]", "", s)
    try:
        return Decimal(clean_str)
    except Exception:
        return None


def parse_date(val: Any) -> Optional[str]:
    if val is None or pd.isna(val):
        return None

    # Conversione diretta di oggetti data o Timestamp nativi generati da pandas e openpyxl
    if hasattr(val, "strftime"):
        return val.strftime("%Y-%m-%d")

    s = str(val).strip()
    if not s or s.lower() in ("nan", "nat", "none"):
        return None

    s_date = s.split(" ")[0].split("T")[0]

    for fmt in ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d"]:
        try:
            dt = datetime.strptime(s_date, fmt)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue

    return None


def match_column(header_candidates: List[str], available_headers: List[str]) -> Optional[str]:
    for candidate in header_candidates:
        for h in available_headers:
            if candidate.lower() == h.lower().strip():
                return h
            if candidate.lower() in h.lower().strip():
                return h
    return None
