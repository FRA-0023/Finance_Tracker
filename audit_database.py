"""
Modulo di audit e verifica dell'integrita del database relazionale locale.
Inbound CLI Adapter che interroga l'AuditIntegrityUseCase del Core esagonale.
"""

from src.container import default_container
from src.core.domain.models import AuditReport


def run_full_audit() -> AuditReport:
    report: AuditReport = default_container.audit_usecase.execute()

    print("=" * 80)
    print("                    AUDIT INTEGRITÀ FINANCE TRACKER")
    print("=" * 80)

    # 1. Metriche di integrita relazionale & hashing
    status_hash = "SUPERATO (0 duplicati)" if report.integrita_hash_ok else "ANOMALIA DUPLICATI"
    print("\n[1] METRICHE DI INTEGRITÀ RELAZIONALE & HASHING")
    print(f"  Totale transazioni memorizzate : {report.totale_transazioni}")
    print(f"  Totale source_hash distinti    : {report.totale_hash_distinti}")
    print(f"  Integrità crittografica (1:1)  : {status_hash}")
    print(f"  Intervallo temporale coperto   : dal {report.data_inizio} al {report.data_fine}")
    print(f"  Transazioni a importo nullo (0) : {report.transazioni_zero} {'(OK)' if report.transazioni_zero == 0 else '(ERRORE)'}")
    print(f"  Spese prive di categoria        : {report.spese_senza_categoria} {'(OK)' if report.spese_senza_categoria == 0 else '(ERRORE)'}")
    print(f"  Non-spese con categoria errata  : {report.non_spese_con_categoria} {'(OK)' if report.non_spese_con_categoria == 0 else '(ERRORE)'}")
    print(f"  Crediti privi di controparte    : {report.crediti_senza_controparte} {'(OK)' if report.crediti_senza_controparte == 0 else '(ERRORE)'}")

    # 2. Consolidato annuale
    print("\n[2] BILANCIO ANNUALE CONSOLIDATO")
    print(f"{'Anno':<6} | {'Tot Tx':>6} | {'Entrate Tot (€)':>15} | {'Spese Tot (€)':>13} | {'Investimenti (€)':>16} | {'Crediti Netti (€)':>17}")
    print("-" * 80)
    for r in report.bilancio_per_anno:
        print(f"{r['anno']:<6} | {r['n_tx']:>6} | {r['entrate']:>15.2f} | {r['uscite']:>13.2f} | {r['investimenti']:>16.2f} | {r['crediti_netti']:>17.2f}")

    # 3. Posizione crediti per controparte
    print("\n[3] POSIZIONE CREDITI PER CONTROPARTE")
    print(f"{'Controparte':<20} | {'Erogato (€)':>12} | {'Rimborsato (€)':>14} | {'Saldo Residuo (€)':>17}")
    print("-" * 70)
    for r in report.crediti_per_controparte:
        print(f"{r['controparte']:<20} | {r['erogato']:>12.2f} | {r['rimborsato']:>14.2f} | {r['residuo']:>17.2f}")

    print("=" * 80)
    return report


if __name__ == "__main__":
    run_full_audit()
