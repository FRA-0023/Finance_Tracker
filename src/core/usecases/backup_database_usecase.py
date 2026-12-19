"""
Caso d'uso per il backup e il ripristino cifrato del database relazionale.
Coordina lo snapshot atomico, la cifratura simmetrica AES-256-GCM e la conservazione nel vault.
"""

import gzip
import os
import secrets
from datetime import datetime
from pathlib import Path
from typing import Optional

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from src.core.domain.exceptions import AuthenticationFailedError
from src.core.ports.backup_storage_port import IBackupStoragePort
from src.core.ports.vault_port import IVaultPort

# 600.000 iterazioni PBKDF2-HMAC-SHA256 rispettano il profilo OWASP per mitigare attacchi brute-force offline sugli snapshot
PBKDF2_ITERATIONS = 600_000
SALT_SIZE = 16
NONCE_SIZE = 12
DEFAULT_CRED_TARGET = "FinanceTracker_MasterPassphrase"


class BackupDatabaseUseCase:
    def __init__(self, storage_port: IBackupStoragePort, vault_port: IVaultPort):
        self.storage = storage_port
        self.vault = vault_port

    def _derive_key(self, passphrase: str, salt: bytes) -> bytes:
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=PBKDF2_ITERATIONS,
        )
        return kdf.derive(passphrase.encode("utf-8"))

    def _encrypt(self, raw_bytes: bytes, passphrase: str) -> bytes:
        # La compressione precede la cifratura per ridurre il payload e rimuovere ridondanze strutturali del dump SQL
        compressed = gzip.compress(raw_bytes, compresslevel=9)
        # Sale e nonce casuali per ogni snapshot garantiscono unicità della coppia chiave-nonce in AES-256-GCM
        salt = os.urandom(SALT_SIZE)
        key = self._derive_key(passphrase, salt)
        nonce = os.urandom(NONCE_SIZE)
        aesgcm = AESGCM(key)
        ciphertext = aesgcm.encrypt(nonce, compressed, None)
        return salt + nonce + ciphertext

    def _decrypt(self, payload: bytes, passphrase: str) -> bytes:
        # Dimensione minima: 16 B salt + 12 B nonce + 16 B tag di autenticazione GCM
        if len(payload) < SALT_SIZE + NONCE_SIZE + 16:
            raise AuthenticationFailedError("Payload di backup corrotto o incompleto.")

        salt = payload[:SALT_SIZE]
        nonce = payload[SALT_SIZE : SALT_SIZE + NONCE_SIZE]
        ciphertext = payload[SALT_SIZE + NONCE_SIZE :]

        key = self._derive_key(passphrase, salt)
        aesgcm = AESGCM(key)
        try:
            # La verifica del tag GCM avviene prima della decompressione per bloccare payload alterati o passphrase errate
            compressed = aesgcm.decrypt(nonce, ciphertext, None)
            return gzip.decompress(compressed)
        except Exception as e:
            raise AuthenticationFailedError("Decifratura fallita: passphrase errata o file compromesso.") from e

    def resolve_passphrase(
        self,
        explicit_passphrase: Optional[str] = None,
        cred_target: str = DEFAULT_CRED_TARGET,
    ) -> str:
        if explicit_passphrase and len(explicit_passphrase.strip()) >= 8:
            return explicit_passphrase.strip()

        vault_key = self.vault.get_secret(cred_target)
        if vault_key and len(vault_key.strip()) >= 8:
            return vault_key.strip()

        env_key = os.getenv("FINANCE_BACKUP_KEY")
        if env_key and len(env_key.strip()) >= 8:
            return env_key.strip()

        # Genera e registra una chiave ad alta entropia al primo utilizzo quando vault ed env ne sono privi,
        # evitando backup in chiaro o blocchi manuali in avvio automatico
        auto_key = secrets.token_urlsafe(32)
        saved = self.vault.set_secret(cred_target, auto_key)
        if saved:
            return auto_key

        raise AuthenticationFailedError("Impossibile risolvere o memorizzare la master passphrase.")

    def execute_backup(
        self,
        explicit_passphrase: Optional[str] = None,
        secondary_dir: Optional[Path] = None,
        retention_days: Optional[int] = 14,
        keep_last: int = 5,
        cred_target: str = DEFAULT_CRED_TARGET,
    ) -> Path:
        passphrase = self.resolve_passphrase(explicit_passphrase, cred_target)
        raw_snapshot = self.storage.create_consistent_snapshot()
        encrypted_payload = self._encrypt(raw_snapshot, passphrase)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"finance_backup_{timestamp}.enc"
        backup_file = self.storage.save_snapshot(encrypted_payload, filename)

        if secondary_dir:
            self.storage.replicate_snapshot(backup_file, secondary_dir)

        # Applica la ritenzione sia in locale sia sulla replica secondaria per mantenere allineate le copie
        self.storage.prune_snapshots(backup_file.parent, keep_last=keep_last, max_age_days=retention_days)
        if secondary_dir:
            self.storage.prune_snapshots(secondary_dir, keep_last=keep_last, max_age_days=retention_days)

        return backup_file

    def execute_restore(
        self,
        backup_file: Path,
        target_path: Path,
        passphrase: Optional[str] = None,
        cred_target: str = DEFAULT_CRED_TARGET,
    ) -> None:
        if not backup_file.exists():
            raise FileNotFoundError(f"File di backup non trovato: {backup_file}")

        master_pass = self.resolve_passphrase(passphrase, cred_target)
        payload = backup_file.read_bytes()
        sql_dump = self._decrypt(payload, master_pass).decode("utf-8")
        self.storage.restore_snapshot(sql_dump, target_path)
