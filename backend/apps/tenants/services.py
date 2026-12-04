"""Écritures tenants. Les évènements vont dans l'outbox (audit alimenté par l'outbox)."""
from django.db import transaction

from apps.core import events
from apps.core.exceptions import DomainError
from apps.core.tenant_context import require_tenant_id

from .models import Company, Establishment

COMPANY_FIELDS = (
    "name", "legal_name", "registration_number", "country_code",
    "payroll_currency_code", "default_language_code", "timezone",
)


@transaction.atomic
def create_company(**data) -> Company:
    """Création d'un tenant (opération plateforme, pas de tenant courant requis).

    L'amorçage des rôles et du premier administrateur est dans `accounts.services.onboard_company`.
    """
    company = Company(**{k: v for k, v in data.items() if k in COMPANY_FIELDS})
    company.full_clean()
    company.save()
    events.publish(
        "company.created", aggregate_type="company", aggregate_id=company.id,
        company_id=company.id, changes={"country_code": company.country_code},
    )
    return company


@transaction.atomic
def create_establishment(*, code: str, name: str, **extra) -> Establishment:
    """Crée un établissement dans le tenant courant."""
    require_tenant_id()
    if Establishment.objects.filter(code=code).exists():
        raise DomainError("Ce code d'établissement existe déjà.", code="establishment.code_taken")
    establishment = Establishment(code=code, name=name, **extra)
    establishment.full_clean(exclude=["company"])
    establishment.save()
    events.publish(
        "establishment.created", aggregate_type="establishment", aggregate_id=establishment.id,
        changes={"code": code, "name": name},
    )
    return establishment
