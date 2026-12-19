"""
Catalogo deterministico degli strumenti: mappatura ISIN-ticker e riconoscimento dell'asset class.
"""

from typing import Dict, Optional

# Mappatura deterministica da ISIN noti di ETF a Ticker di mercato
ISIN_TO_TICKER_MAP: Dict[str, str] = {
    # Vanguard
    "IE00BK5BQT80": "VWCE",
    "IE00B3RBWM25": "VWRL",
    "IE00B3XXRP09": "VUSA",
    "IE00B8GKDB10": "VHYL",
    "IE00BMVB5P51": "VNGA80",
    "IE00BMVB5R75": "VNGA60",
    "IE00BMVB5N38": "VNGA40",
    "IE00BMVB5Q68": "VNGA20",
    "IE00BFMXXD54": "V3AA",
    "IE00BG47KB92": "VUAA",
    # iShares
    "IE00B4L5Y983": "SWDA",
    "IE00B5BMR087": "CSSPX",
    "IE00BKM4GZ49": "EIMI",
    "IE00BKM4GZ66": "EIMI",
    "IE00BGV5VN51": "QDVE",
    "IE00BJ5JNY98": "WITS",
    "IE00BJ5JNZ06": "WHCS",
    "IE00B0M62Q58": "IQQH",
    "IE00B0M63177": "SX5E",
    "IE00B3F81R35": "EXXT",
    "IE00B53SZB19": "CSNDX",
    "IE00BYX2JD69": "AGGH",
    # Xtrackers
    "LU0274208692": "XDWD",
    "LU0290358497": "XEON",
    "LU0380865021": "XESC",
    "IE00BJ0KDQ92": "XDWX",
    "IE00BYZNF849": "XIFE",
    # Amundi / Lyxor
    "LU1681045370": "LCWD",
    "LU1681043599": "MEUD",
    "LU1681047236": "C3M",
    "LU1781541179": "PRAW",
    "LU1617164998": "HYS",
    "FR0010315770": "CS5",
    # Invesco & WisdomTree
    "IE00B23LNQ02": "EQQQ",
    "GB00B15KYF40": "PHAU",
}

_ETF_KEYWORDS = [
    "ETF", "UCITS", "VANGUARD", "ISHARES", "XTRACKERS", "AMUNDI",
    "INVESCO", "SPDR", "LYXOR", "WISDOMTREE", "VANECK", "BNP PARIBAS EASY",
    "CORE MSCI", "MSCI WORLD", "S&P 500", "ALL-WORLD", "FTSE", "EMERGING MARKETS",
    "AGGREGATE BOND", "TREASURY", "GOV BOND",
]

_ETF_POPULAR_TICKERS = {
    "VWCE", "SWDA", "CSSPX", "EIMI", "MEUD", "XEON", "QDVE", "VHYL",
    "VNGA80", "VNGA60", "IWDA", "EMIM", "XDWD", "SXR8", "LCWD", "SUSW",
    "SMEA", "SMH", "C3M", "LEVMIB",
}


_FX_CURRENCY_CODES = {
    "USD", "GBP", "CHF", "JPY", "AUD", "CAD", "NZD", "SEK", "NOK", "DKK", "PLN", "CNY", "HKD", "SGD",
}


def detect_asset_class(
    ticker: str,
    nome: str,
    isin: Optional[str] = None,
    explicit_class: Optional[str] = None,
) -> str:
    # Rispetta le asset class esplicite diverse dal default generico Azionario
    if explicit_class and explicit_class.strip().upper() in ["ETF", "CRYPTO", "OBBLIGAZIONARIO", "COMMODITY", "FONDO", "VALUTE", "MATERIE PRIME"]:
        return "Valute" if explicit_class.strip().upper() == "VALUTE" else explicit_class.strip().upper()

    clean_ticker = ticker.strip().upper()
    if clean_ticker in _FX_CURRENCY_CODES or clean_ticker.endswith("=X") or "/" in clean_ticker:
        return "Valute"

    text_to_scan = f"{ticker} {nome} {isin or ''}".upper()

    if any(kw in text_to_scan for kw in _ETF_KEYWORDS) or ticker.upper() in _ETF_POPULAR_TICKERS:
        return "ETF"

    # Riconoscimento fondi ed ETF domiciliati in Irlanda o Lussemburgo
    if isin and (isin.startswith("IE") or isin.startswith("LU")):
        return "ETF"

    return explicit_class or "Azionario"
