"""PermissionService : point unique d'évaluation des permissions (côté serveur)."""
from . import selectors


def has_permission(user, company_id, code: str) -> bool:
    if not getattr(user, "is_authenticated", False):
        return False
    return code in selectors.effective_permission_codes(user, company_id)
