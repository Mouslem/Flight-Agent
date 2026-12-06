from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Fare:
    price: float
    currency: str
    depart_date: str
    return_date: str | None
    airlines: str
    stops: int
    duration_min: int
    summary: str
    link: str
