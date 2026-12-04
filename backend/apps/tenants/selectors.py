"""Lectures tenants. Toujours scopées par le tenant courant (TenantManager)."""
from apps.core.tenant_context import require_tenant_id

from .models import Company, Establishment


def get_current_company() -> Company:
    return Company.objects.get(id=require_tenant_id())


def list_establishments():
    return Establishment.objects.order_by("code")


def get_establishment(public_id):
    """Lève `Establishment.DoesNotExist` si l'objet est absent OU d'un autre tenant (→ 404)."""
    return Establishment.objects.get(public_id=public_id)
