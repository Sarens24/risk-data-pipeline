"""The Check type and the registry every check module adds itself to."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Check:
    name: str        # e.g. "duplicate_position"
    dimension: str   # one of the six data-quality dimensions
    severity: str    # "error" or "warning"
    sql: str         # returns entity_key, detail; may use :as_of_date and threshold params


REGISTRY: list[Check] = []


def register(check: Check) -> Check:
    """Add a check to the registry so the runner finds it."""
    REGISTRY.append(check)
    return check