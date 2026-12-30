"""Operator setting: container services the app may recreate after a key change.

The list lives in default.yaml (vault.restart_services) and can be overridden by
the operator with VAULT__RESTART_SERVICES. Callers read it once at import.
Add-ons cannot change it.
"""

from app.config.loader import config


def read_restart_services() -> tuple:
    """Return the operator-approved service names as a non-empty tuple."""
    raw = config.get("vault.restart_services")
    if isinstance(raw, str):
        raw = raw.replace(",", " ").split()
    names = []
    if isinstance(raw, (list, tuple)):
        for item in raw:
            if isinstance(item, str):
                name = item.strip()
                if name and name not in names:
                    names.append(name)
    if not names:
        names = ["openvoiceui"]
    return tuple(names)
