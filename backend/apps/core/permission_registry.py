"""Registre des permissions : chaque app DÉCLARE son catalogue (dans `AppConfig.ready`), personne n'importe celui
des autres. Évite les imports inversés (ex. `accounts` important `payroll`) : le graphe de dépendances de
l'architecture reste du bas niveau vers le haut niveau.

Une permission « sensible » (paie, gestion des accès, audit, pointage…) peut exiger la 2FA (voir accounts.api_permissions).
"""
_entries: dict[str, list[tuple[str, str]]] = {}
_sensitive: dict[str, frozenset[str]] = {}
_employee: dict[str, frozenset[str]] = {}


def register(app_label: str, entries, *, sensitive=(), employee=()) -> None:
    entries = list(entries)
    codes = {code for code, _ in entries}
    unknown = set(sensitive) - codes
    if unknown:
        raise ValueError(f"{app_label}: permissions sensibles inconnues : {sorted(unknown)}")
    for code in codes:
        owner = next((a for a, e in _entries.items() if a != app_label and code in {c for c, _ in e}), None)
        if owner:
            raise ValueError(f"permission {code} déjà déclarée par {owner}")
        if code.split(".")[0] != app_label:  # le préfixe d'un code est le module qui le possède
            raise ValueError(f"{code} doit commencer par « {app_label}. »")
    # Permissions « pour soi » du rôle système Employé : jamais sensibles, jamais une lecture élargie.
    bad = (set(employee) - codes) | (set(employee) & set(sensitive))
    if bad:
        raise ValueError(f"{app_label}: permissions Employé invalides : {sorted(bad)}")
    _entries[app_label] = entries
    _sensitive[app_label] = frozenset(sensitive)
    _employee[app_label] = frozenset(employee)


def catalog() -> list[tuple[str, str]]:
    return [pair for app in sorted(_entries) for pair in _entries[app]]


def all_codes() -> list[str]:
    return [code for code, _ in catalog()]


def sensitive_codes() -> frozenset[str]:
    return frozenset().union(*_sensitive.values()) if _sensitive else frozenset()


def employee_codes() -> list[str]:
    return sorted(frozenset().union(*_employee.values())) if _employee else []
