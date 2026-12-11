"""
Adapter per Windows Credential Manager tramite API Win32 Advapi32.
Fornisce archiviazione persistente nel vault protetto di sistema senza dipendenze esterne.
"""

import ctypes
from ctypes import wintypes
import hmac
import sys
from typing import Optional

from src.core.ports.vault_port import IVaultPort


class CREDENTIAL(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_char)),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]

PCREDENTIAL = ctypes.POINTER(CREDENTIAL)


class WindowsVaultAdapter(IVaultPort):
    """
    Interroga advapi32.dll via ctypes per delegare la protezione della passphrase a Windows DPAPI
    senza dipendenze pip esterne o file segreti su disco.
    """

    def get_secret(self, target_name: str) -> Optional[str]:
        if sys.platform != "win32":
            return None
        try:
            advapi32 = ctypes.windll.advapi32
            CredReadW = advapi32.CredReadW
            CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(PCREDENTIAL)]
            CredReadW.restype = wintypes.BOOL
            CredFree = advapi32.CredFree
            CredFree.argtypes = [ctypes.c_void_p]

            p_cred = PCREDENTIAL()
            # 1 corrisponde a CRED_TYPE_GENERIC nel Credential Manager
            success = CredReadW(target_name, 1, 0, ctypes.byref(p_cred))
            if not success:
                return None

            cred = p_cred.contents
            try:
                raw_bytes = ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize)
            finally:
                # Rilascia il buffer nativo allocato da advapi32 per prevenire memory leak di credenziali
                CredFree(p_cred)

            try:
                return raw_bytes.decode("utf-16-le")
            except UnicodeDecodeError:
                return raw_bytes.decode("utf-8")
        except Exception:
            return None

    def set_secret(self, target_name: str, secret: str) -> bool:
        if sys.platform != "win32":
            return False
        try:
            advapi32 = ctypes.windll.advapi32
            CredWriteW = advapi32.CredWriteW
            CredWriteW.argtypes = [PCREDENTIAL, wintypes.DWORD]
            CredWriteW.restype = wintypes.BOOL

            raw_bytes = secret.encode("utf-16-le")
            cred = CREDENTIAL()
            # Persistenza CRED_PERSIST_LOCAL_MACHINE (2): rende la chiave disponibile tra riavvii sul profilo locale
            cred.Flags = 0
            cred.Type = 1
            cred.TargetName = target_name
            cred.Comment = "Finance Tracker Master Backup Passphrase"
            cred.CredentialBlobSize = len(raw_bytes)
            cred.CredentialBlob = ctypes.cast(ctypes.c_char_p(raw_bytes), ctypes.POINTER(ctypes.c_char))
            cred.Persist = 2
            cred.AttributeCount = 0
            cred.Attributes = None
            cred.TargetAlias = None
            cred.UserName = "FinanceTracker"

            return bool(CredWriteW(ctypes.byref(cred), 0))
        except Exception:
            return False

    def delete_secret(self, target_name: str) -> bool:
        if sys.platform != "win32":
            return False
        try:
            advapi32 = ctypes.windll.advapi32
            CredDeleteW = advapi32.CredDeleteW
            CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
            CredDeleteW.restype = wintypes.BOOL
            return bool(CredDeleteW(target_name, 1, 0))
        except Exception:
            return False

    def verify_secret(self, candidate: str, target_name: str) -> bool:
        if not candidate or len(candidate.strip()) < 8:
            return False
        stored = self.get_secret(target_name)
        if not stored:
            return False
        # Confronto a tempo costante per neutralizzare timing side-channel sul controllo della passphrase
        return hmac.compare_digest(candidate.strip(), stored.strip())
