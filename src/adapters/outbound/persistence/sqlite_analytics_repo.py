"""
Adapter SQLite di sola lettura per i moduli analitici e il calcolo del patrimonio netto.
"""

from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Any, Dict, Iterator, List, Optional, Sequence

import pandas as pd

from db import get_connection
from src.core.ports.analytics_repository import IAnalyticsReadPort, IAnalyticsSession


class _SqliteAnalyticsSession(IAnalyticsSession):
    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn

    def fetch_one(self, query: str, params: Sequence[Any] = ()) -> Optional[Dict[str, Any]]:
        row = self._conn.execute(query, params).fetchone()
        return dict(row) if row is not None else None

    def fetch_all(self, query: str, params: Sequence[Any] = ()) -> List[Dict[str, Any]]:
        rows = self._conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]

    def read_dataframe(self, query: str, params: Sequence[Any] = ()) -> pd.DataFrame:
        return pd.read_sql_query(query, self._conn, params=list(params) if params else None)


class SqliteAnalyticsRepository(IAnalyticsReadPort):
    """Espone sessioni SQLite isolate dietro IAnalyticsSession per disaccoppiare i modelli econometrici dal driver."""

    def __init__(self, db_path: Path):
        self.db_path = db_path

    @contextmanager
    def session(self) -> Iterator[IAnalyticsSession]:
        conn = get_connection(self.db_path)
        try:
            yield _SqliteAnalyticsSession(conn)
        finally:
            conn.close()
