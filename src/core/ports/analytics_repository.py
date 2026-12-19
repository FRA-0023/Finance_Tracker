"""
Interfaccia della porta di sola lettura per interrogazioni analitiche e calcolo patrimonio netto.
"""

from abc import ABC, abstractmethod
from contextlib import AbstractContextManager
from typing import Any, Dict, List, Optional, Sequence

import pandas as pd


class IAnalyticsSession(ABC):
    @abstractmethod
    def fetch_one(self, query: str, params: Sequence[Any] = ()) -> Optional[Dict[str, Any]]:
        pass

    @abstractmethod
    def fetch_all(self, query: str, params: Sequence[Any] = ()) -> List[Dict[str, Any]]:
        pass

    @abstractmethod
    def read_dataframe(self, query: str, params: Sequence[Any] = ()) -> pd.DataFrame:
        pass


class IAnalyticsReadPort(ABC):
    @abstractmethod
    def session(self) -> AbstractContextManager[IAnalyticsSession]:
        """Apre una sessione di lettura garantendo la chiusura deterministica delle risorse."""
        pass
