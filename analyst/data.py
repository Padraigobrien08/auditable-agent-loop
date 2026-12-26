"""The table under investigation, and how it is split into weeks to explore and weeks held back."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

import numpy as np
import pandas as pd

#: Share of the most recent rows no model is fitted on until the final check.
HELD_BACK_SHARE = 1 / 6


@dataclass(frozen=True)
class Identity:
    """``result = left * right`` in every row, so it is arithmetic and not something to estimate."""

    result: str
    left: str
    right: str


@dataclass(frozen=True)
class Dataset:
    frame: pd.DataFrame
    time_column: str

    def __post_init__(self) -> None:
        ordered = self.frame.sort_values(self.time_column).reset_index(drop=True)
        object.__setattr__(self, "frame", ordered)

    @property
    def metrics(self) -> list[str]:
        return [c for c in self.frame.columns if pd.api.types.is_numeric_dtype(self.frame[c])]

    @property
    def explored_rows(self) -> int:
        return len(self.frame) - round(len(self.frame) * HELD_BACK_SHARE)

    @property
    def explored(self) -> pd.DataFrame:
        return self.frame.head(self.explored_rows)

    def identities(self) -> list[Identity]:
        found = []
        for left, right in combinations(self.metrics, 2):
            product = self.frame[left] * self.frame[right]
            for result in self.metrics:
                if result in (left, right):
                    continue
                if np.allclose(self.frame[result], product, rtol=1e-4, atol=0.01):
                    found.append(Identity(result, left, right))
        return found
