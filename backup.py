"""
Modulo di backup e disaster recovery con cifratura client-side AES-256-GCM.
Inbound CLI Adapter e Composition Facade che delega a BackupDatabaseUseCase e WindowsVaultAdapter.
"""

import argparse
import getpass
import sys
from pathlib import Path
from typing import Optional

from config import (
    DATABASE_PATH,
    DEFAULT_SECONDARY_BACKUP_DIR,
    BACKUP_KEEP_LAST,
    BACKUP_RETENTION_DAYS,
)
from src.container import default_container
from src.core.usecases.backup_database_usecase import DEFAULT_CRED_TARGET


def verify_master_passphrase(candidate: str, cred_target: str = DEFAULT_CRED_TARGET) -> bool:
    # Delega al container condiviso per mantenere identiche regole di validazione tra CLI e UI Streamlit
    return default_container.vault_adapter.verify_secret(candidate, cred_target)


def get_credential_from_vault(cred_target: str = DEFAULT_CRED_TARGET) -> Optional[str]:
    return default_container.vault_adapter.get_secret(cred_target)


def store_credential_in_vault(passphrase: str, cred_target: str = DEFAULT_CRED_TARGET) -> bool:
    return default_container.vault_adapter.set_secret(cred_target, passphrase)


def delete_credential_from_vault(cred_target: str = DEFAULT_CRED_TARGET) -> bool:
    return default_container.vault_adapter.delete_secret(cred_target)


def run_backup(
    passphrase: Optional[str] = None,
    secondary_dir: Optional[Path] = None,
    retention_days: Optional[int] = BACKUP_RETENTION_DAYS,
    keep_last: int = BACKUP_KEEP_LAST,
    cred_target: str = DEFAULT_CRED_TARGET,
) -> Path:
    return default_container.backup_usecase.execute_backup(
        explicit_passphrase=passphrase,
        secondary_dir=secondary_dir,
        retention_days=retention_days,
        keep_last=keep_last,
        cred_target=cred_target,
    )


def run_restore(
    backup_file: Path,
    target_db_path: Path,
    passphrase: Optional[str] = None,
    cred_target: str = DEFAULT_CRED_TARGET,
) -> None:
    default_container.backup_usecase.execute_restore(
        backup_file=backup_file,
        target_path=target_db_path,
        passphrase=passphrase,
        cred_target=cred_target,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Gestione backup e disaster recovery cifrato.")
    parser.add_argument("--backup", action="store_true", help="Esegue un nuovo backup cifrato")
    parser.add_argument("--restore", type=str, help="Percorso del file .enc da ripristinare")
    parser.add_argument("--target", type=str, default=str(DATABASE_PATH), help="Percorso del DB di destinazione per il ripristino")
    parser.add_argument("--secondary", type=str, help="Percorso cartella secondaria (es. cartella OneDrive)")
    parser.add_argument("--retention-days", type=int, default=BACKUP_RETENTION_DAYS, help=f"Giorni massimi di conservazione snapshot (default: {BACKUP_RETENTION_DAYS})")
    parser.add_argument("--keep-last", type=int, default=BACKUP_KEEP_LAST, help=f"Numero massimo di snapshot da preservare (default: {BACKUP_KEEP_LAST})")
    parser.add_argument("--cred-target", type=str, default=DEFAULT_CRED_TARGET, help="Nome target in Windows Credential Manager")
    parser.add_argument("--passphrase", type=str, help="Passphrase esplicita per esecuzione automatizzata")
    parser.add_argument("--store-key", action="store_true", help="Salva in modo interattivo la passphrase in Windows Credential Manager")
    parser.add_argument("--delete-key", action="store_true", help="Rimuove la passphrase da Windows Credential Manager")

    args = parser.parse_args()

    if args.store_key:
        input_key = getpass.getpass("Inserisci la passphrase da salvare nel Credential Manager: ")
        if not input_key or len(input_key.strip()) < 8:
            print("Errore: la passphrase deve contenere almeno 8 caratteri.")
            sys.exit(1)
        ok = store_credential_in_vault(input_key.strip(), args.cred_target)
        if ok:
            print(f"Passphrase memorizzata con successo sotto il target: '{args.cred_target}'")
        else:
            print("Errore durante il salvataggio nel Credential Manager.")
            sys.exit(1)

    elif args.delete_key:
        ok = delete_credential_from_vault(args.cred_target)
        if ok:
            print(f"Target '{args.cred_target}' eliminato con successo dal Credential Manager.")
        else:
            print("Errore durante l'eliminazione della credenziale o target non presente.")

    elif args.restore:
        run_restore(Path(args.restore), Path(args.target), passphrase=args.passphrase, cred_target=args.cred_target)

    else:
        # La replica su OneDrive resta attiva di default per proteggere i backup da guasti al disco locale; "--secondary none" la disattiva
        if args.secondary:
            sec_path = None if args.secondary.lower() == "none" else Path(args.secondary)
        else:
            sec_path = DEFAULT_SECONDARY_BACKUP_DIR

        bk_path = run_backup(
            passphrase=args.passphrase,
            secondary_dir=sec_path,
            retention_days=args.retention_days,
            keep_last=args.keep_last,
            cred_target=args.cred_target,
        )
        print(f"[OK] Backup cifrato completato con successo in: {bk_path}")
        if sec_path:
            replica_file = sec_path / bk_path.name
            if replica_file.exists():
                print(f"[OK] Replica remota sincronizzata in: {replica_file}")
