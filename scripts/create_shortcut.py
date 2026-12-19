"""
Script di utilita per generare il collegamento desktop Windows per Finance Tracker.
Configura l'icona personalizzata e la directory di lavoro sul Desktop dell'utente.
"""

from pathlib import Path
import sys


def create_shortcut() -> None:
    if sys.platform != "win32":
        raise RuntimeError("La creazione del collegamento desktop (.lnk) è supportata solo su Windows.")

    import win32com.client

    desktop_dir = Path.home() / "Desktop"
    if not desktop_dir.exists():
        desktop_dir.mkdir(parents=True, exist_ok=True)

    shortcut_path = desktop_dir / "Finance Tracker.lnk"
    project_dir = Path(__file__).resolve().parent.parent
    start_script = project_dir / "scripts" / "start_dashboard.ps1"
    ico_path = project_dir / "finance_tracker.ico"

    wsh = win32com.client.Dispatch("WScript.Shell")
    shortcut = wsh.CreateShortcut(str(shortcut_path))
    shortcut.TargetPath = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
    shortcut.Arguments = f'-ExecutionPolicy Bypass -File "{str(start_script)}"'
    shortcut.WorkingDirectory = str(project_dir)
    shortcut.IconLocation = f"{str(ico_path)},0"
    shortcut.Description = "Finance Tracker OS - Gestione Finanziaria e Patrimoniale"
    shortcut.Save()

    print(f"[OK] Collegamento creato con successo in: {shortcut_path}")
    print(f"     Target: {start_script}")
    print(f"     Icona : {ico_path}")


if __name__ == "__main__":
    create_shortcut()
