"""
Modulo CLI per l'ingestione deterministica di operazioni di investimento da file CSV broker (PAC/ETF/Azioni).
Inbound Adapter per IngestBrokerCsvUseCase e IPortfolioRepository.
"""

import argparse
import sys
from pathlib import Path

from src.container import default_container


def print_portfolio_summary():
    repo = default_container.portfolio_repo
    summary = repo.get_portfolio_summary()

    print("\n" + "=" * 115)
    print("                                 SINTESI PORTAFOGLIO INVESTIMENTI & ETF")
    print("=" * 115)

    if not summary:
        print("  Nessuna operazione registrata nel portafoglio titoli.")
        print("=" * 115 + "\n")
        return

    print(f"{'Ticker':<7} | {'Nome Strumento':<22} | {'Classe':<6} | {'Quote':<7} | {'PMC (€)':<8} | {'Prezzo (€)':<10} | {'Investito (€)':<14} | {'Valore (€)':<11} | {'Gain (€)':<10} | {'Dividendi':<10} | {'Total Return (€)':<17} | {'TR %'}")
    print("-" * 148)

    totale_investito = 0.0
    totale_valore_mercato = 0.0
    totale_commissioni = 0.0
    totale_dividendi = 0.0

    for s in summary:
        quote = float(s["quote_possedute"])
        pmc = float(s["pmc"])
        comm = float(s.get("totale_commissioni") or 0.0)
        investito = float(s["capitale_investito_netto"])
        prezzo_att = float(s.get("prezzo_attuale") or pmc)
        val_mercato = float(s.get("valore_mercato") or (quote * prezzo_att))
        gain = float(s.get("plusvalenza_euro") or (val_mercato - investito))
        dividendi = float(s.get("totale_dividendi") or 0.0)
        tr_euro = float(s.get("total_return_euro") or (gain + dividendi))
        tr_pct = float(s.get("total_return_pct") or 0.0)

        totale_investito += investito
        totale_valore_mercato += val_mercato
        totale_commissioni += comm
        totale_dividendi += dividendi

        print(
            f"{s['ticker']:<7} | {s['nome'][:22]:<22} | {s['asset_class']:<6} | {quote:<7.1f} | "
            f"{pmc:<8.2f} | {prezzo_att:>8.2f} € | {investito:>12.2f} € | {val_mercato:>9.2f} € | "
            f"{gain:>+8.2f} € | {dividendi:>8.2f} € | {tr_euro:>+15.2f} € | {tr_pct:>+6.2f} %"
        )

    tot_plusvalenza = totale_valore_mercato - totale_investito
    tot_tr_euro = tot_plusvalenza + totale_dividendi
    tot_tr_pct = (tot_tr_euro / totale_investito * 100.0) if totale_investito > 0 else 0.0

    print("-" * 148)
    print(f"Capitale Investito : {totale_investito:,.2f} € | Controvalore di Mercato: {totale_valore_mercato:,.2f} €")
    print(f"Dividendi Incassati: {totale_dividendi:,.2f} € | Total Return Netto (con Dividendi): {tot_tr_euro:+,.2f} € ({tot_tr_pct:+.2f} %)\n")


def main():
    parser = argparse.ArgumentParser(description="Ingestione operazioni di investimento e PAC da file Excel (.xlsx/.xls) o CSV.")
    parser.add_argument("--file", type=str, help="Percorso del file Excel (.xlsx/.xls) o CSV da importare")
    parser.add_argument("--asset-class", type=str, default="ETF", help="Asset class predefinita (es. ETF, Azionario, Crypto)")
    parser.add_argument("--summary", action="store_true", help="Mostra solo la sintesi del portafoglio titoli")
    parser.add_argument("--update-prices", action="store_true", help="Aggiorna le quotazioni live da mercati finanziari")

    args = parser.parse_args()

    if args.update_prices:
        print("\nAggiornamento quotazioni di mercato da Yahoo Finance in corso...")
        res = default_container.market_price_adapter.update_portfolio_prices()
        for t, r in res.items():
            status = r.get("status", "ok")
            p = r.get("prezzo", "-")
            sym = r.get("simbolo_mercato", t)
            print(f"  • {t:<10} ({sym}): {p} EUR [{status}]")
        print("Aggiornamento completato con successo.")
        print_portfolio_summary()
        return

    if args.summary:
        print_portfolio_summary()
        return

    if not args.file:
        print("Uso: python ingest_investimenti.py --file <percorso_file.csv>")
        print("     oppure: python ingest_investimenti.py --summary")
        sys.exit(1)

    file_path = Path(args.file)
    if not file_path.exists():
        print(f"Errore: file non trovato in: {file_path}")
        sys.exit(1)

    print(f"\nAvvio importazione da: {file_path.name}...")
    usecase = default_container.ingest_broker_csv_usecase
    result = usecase.execute(file_path, asset_class_default=args.asset_class)

    print("\n" + "=" * 60)
    print("                 ESITO INGESTIONE INVESTIMENTI")
    print("=" * 60)
    print(f"  Totale righe elaborate     : {result.totale_righe}")
    print(f"  Operazioni nuove inserite  : {result.operazioni_inserite}")
    print(f"  Operazioni duplicate saltate: {result.operazioni_duplicate}")

    if result.errori:
        print("\n  Avvisi/Errori rilevati durante il parsing:")
        for err in result.errori[:10]:
            print(f"    - {err}")
        if len(result.errori) > 10:
            print(f"    ... e altri {len(result.errori) - 10} errori.")
    print("=" * 60)

    print_portfolio_summary()


if __name__ == "__main__":
    main()
