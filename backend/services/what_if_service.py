"""
The tables a what-if question can be asked about: for now, one bundled demo shop.

No database and no model call. The analyst works out what each column is for itself.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pandas as pd

from analyst import Dataset

_DATASETS = Path(__file__).resolve().parents[2] / "demo" / "datasets"

#: Slug -> (file, time column).
_CATALOG = {"shop-sales": ("shop_ads.csv", "week")}


class DatasetNotFound(LookupError):
    """No bundled dataset has this name."""


class InvalidScenario(ValueError):
    """The scenario names an unknown column or a value outside its limits."""


@lru_cache(maxsize=len(_CATALOG))
def dataset_for_analyst(slug: str) -> Dataset:
    if slug not in _CATALOG:
        raise DatasetNotFound(slug)
    filename, time_column = _CATALOG[slug]
    return Dataset(pd.read_csv(_DATASETS / filename), time_column)
