"""Écritures des contrats. Règles : pas de chevauchement (sauf autorisation de l'entreprise), quatre yeux à l'activation,
rémunération datée en ajout seul, aucune règle légale codée (types propres à l'entreprise)."""
import calendar
import re
from datetime import date, timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Q

from apps.core import events
from apps.core.exceptions import DomainError
from apps.core.tenant_context import require_tenant_id
from apps.employees.models import Employee
from apps.organization.models import JobPosition
from apps.tenants.models import Company, Establishment

from .models import Contract, ContractAmendment, ContractSalary, ContractType, ContractTypeRule

EDITABLE = ("start_date", "end_date", "trial_end_date", "working_time_rate", "currency_code")
LIVE = ("draft", "in_validation", "active", "suspended")


def _err(message, code):
    raise DomainError(message, code=f"contracts.{code}")


# ------------------------------------------------------------------------------------------ Types

@transaction.atomic
def create_type(*, code: str, label: str, is_fixed_term: bool = False) -> ContractType:
    require_tenant_id()
    ctype = ContractType(code=code, label=label, is_fixed_term=is_fixed_term)
    ctype.full_clean(exclude=["company"], validate_unique=False)
    try:
        with transaction.atomic():
            ctype.save()
    except IntegrityError:
        _err("Ce code de type existe déjà.", "type_code_taken")
    events.publish("contract_type.created", aggregate_type="contract_type", aggregate_id=ctype.id, changes={"code": code})
    return ctype


@transaction.atomic
def update_type(ctype: ContractType, *, label=None, is_active=None) -> ContractType:
    """`is_fixed_term` ne change pas : il conditionne les contrats déjà saisis."""
    if label is not None:
        ctype.label = label
    if is_active is not None:
        ctype.is_active = is_active
    ctype.save()
    events.publish("contract_type.updated", aggregate_type="contract_type", aggregate_id=ctype.id)
    return ctype


# ------------------------------------------------------------------------------------------ Validations

def _validate_terms(*, contract_type, start_date, end_date, trial_end_date, rate, currency):
    if contract_type.is_fixed_term and end_date is None:
        _err("Un contrat à durée déterminée exige une date de fin.", "end_date_required")
    if not contract_type.is_fixed_term and end_date is not None:
        _err("Ce type de contrat n'a pas de date de fin.", "end_date_not_allowed")
    if end_date is not None and end_date < start_date:
        _err("La date de fin précède le début.", "dates_invalid")
    if trial_end_date is not None and (trial_end_date < start_date or (end_date is not None and trial_end_date > end_date)):
        _err("La fin de période d'essai doit être comprise dans le contrat.", "trial_invalid")
    if not (Decimal("0") < rate <= Decimal("1")):
        _err("Le taux d'activité doit être compris entre 0 (exclu) et 1.", "rate_invalid")
    if not re.fullmatch(r"[A-Z]{3}", currency or ""):
        _err("Code devise invalide.", "currency_invalid")
    rules = enforced_rules(contract_type)
    if "trial_max_days" in rules and trial_end_date is not None and (trial_end_date - start_date).days + 1 > rules["trial_max_days"]:
        _err(f"La période d'essai dépasse {rules['trial_max_days']} jours (règle sourcée du type).", "trial_too_long")
    if "max_duration_months" in rules and end_date is not None and end_date > _last_day(start_date, rules["max_duration_months"]):
        _err(f"La durée dépasse {rules['max_duration_months']} mois (règle sourcée du type).", "duration_too_long")


def _add_months(day: date, months: int) -> date:
    index = day.month - 1 + months
    year, month = day.year + index // 12, index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def _last_day(start: date, months: int) -> date:
    """Dernier jour INCLUS d'une durée de `months` mois commençant à `start` (5 janv. + 12 mois -> 4 janv. suivant)."""
    return _add_months(start, months) - timedelta(days=1)


def enforced_rules(contract_type: ContractType) -> dict:
    """Règles APPLIQUÉES : uniquement celles dont le statut est `sourced` ou `validated` (source obligatoire en base)."""
    return {r.kind: r.value for r in ContractTypeRule.objects.filter(contract_type=contract_type, status__in=["sourced", "validated"],
                                                                      kind__in=ContractTypeRule.ENFORCED)}


@transaction.atomic
def set_rule(ctype: ContractType, *, kind: str, value: int, status: str = "draft", source_url: str = "", note: str = "") -> ContractTypeRule:
    """Crée ou remplace la règle `kind` du type. Sans source, la règle reste en brouillon et n'est PAS appliquée."""
    if kind not in dict(ContractTypeRule.KINDS):
        _err("Type de règle inconnu.", "rule_kind_invalid")
    if status not in dict(ContractTypeRule.STATUS):
        _err("Statut de règle inconnu.", "rule_status_invalid")
    if status != "draft" and not source_url.strip():
        _err("Une règle `sourced` ou `validated` exige une source (URL).", "rule_source_required")
    if value < 0:
        _err("La valeur ne peut pas être négative.", "rule_value_invalid")
    rule, _ = ContractTypeRule.objects.update_or_create(
        contract_type=ctype, kind=kind,
        defaults={"value": value, "status": status, "source_url": source_url.strip(), "note": note.strip()})
    events.publish("contract_type.rule_set", aggregate_type="contract_type", aggregate_id=ctype.id,
                   changes={"kind": kind, "status": status})
    return rule


@transaction.atomic
def remove_rule(ctype: ContractType, *, kind: str) -> None:
    ContractTypeRule.objects.filter(contract_type=ctype, kind=kind).delete()
    events.publish("contract_type.rule_removed", aggregate_type="contract_type", aggregate_id=ctype.id, changes={"kind": kind})


def _overlaps(employee: Employee, start: date, end, exclude_id=None) -> bool:
    others = Contract.objects.filter(employee=employee).exclude(pk=exclude_id)
    for other in others:
        other_end = other.end_date
        if (other_end is None or other_end >= start) and (end is None or other.start_date <= end):
            return True
    return False


def _check_overlap(employee: Employee, start, end, exclude_id=None):
    company = Company.objects.get(id=require_tenant_id())
    if not company.allow_concurrent_contracts and _overlaps(employee, start, end, exclude_id):
        _err("Ce contrat chevauche un autre contrat du même employé.", "overlap")


def _lookup(model, public_id, code, message):
    try:
        return model.objects.get(public_id=public_id)
    except model.DoesNotExist:
        _err(message, code)


def _lock_employee(public_id) -> Employee:
    """Verrou sur l'employé : sérialise les créations concurrentes (MySQL n'a pas de contrainte d'exclusion de plages)."""
    try:
        return Employee.objects.select_for_update().get(public_id=public_id)
    except Employee.DoesNotExist:
        _err("Employé introuvable.", "employee_not_found")


# ------------------------------------------------------------------------------------------ Contrat

@transaction.atomic
def create_contract(*, actor, employee_public_id, establishment_public_id, contract_type_public_id, start_date: date, end_date=None,
                    trial_end_date=None, working_time_rate=Decimal("1"), currency_code=None, position_public_id=None) -> Contract:
    employee = _lock_employee(employee_public_id)
    if employee.status == "exited":
        _err("L'employé a quitté l'entreprise.", "employee_exited")
    establishment = _lookup(Establishment, establishment_public_id, "establishment_not_found", "Établissement introuvable.")
    ctype = _lookup(ContractType, contract_type_public_id, "type_not_found", "Type de contrat introuvable.")
    if not ctype.is_active:
        _err("Ce type de contrat est désactivé.", "type_inactive")
    position = _lookup(JobPosition, position_public_id, "position_not_found", "Poste introuvable.") if position_public_id else None
    currency = currency_code or Company.objects.get(id=require_tenant_id()).payroll_currency_code
    rate = Decimal(working_time_rate)
    _validate_terms(contract_type=ctype, start_date=start_date, end_date=end_date, trial_end_date=trial_end_date, rate=rate, currency=currency)
    _check_overlap(employee, start_date, end_date)
    contract = Contract(employee=employee, establishment=establishment, position=position, contract_type=ctype, start_date=start_date,
                        end_date=end_date, trial_end_date=trial_end_date, working_time_rate=rate, currency_code=currency, created_by=actor)
    contract.save()
    events.publish("contract.created", aggregate_type="contract", aggregate_id=contract.id,
                   changes={"employee_id": employee.id, "type": ctype.code, "start_date": start_date.isoformat()})
    return contract


@transaction.atomic
def update_draft(contract: Contract, *, expected_version=None, **fields) -> Contract:
    """Seul un BROUILLON se modifie. Un contrat actif ne change que par avenant (rémunération) ou rupture."""
    contract = Contract.objects.select_for_update().select_related("contract_type", "employee").get(pk=contract.pk)
    if contract.status != "draft":
        _err("Seul un brouillon peut être modifié.", "not_draft")
    if expected_version is not None and expected_version != contract.version:
        _err("Le contrat a été modifié entre-temps : rechargez-le.", "version_conflict")
    for name, value in fields.items():
        if name in EDITABLE:
            setattr(contract, name, Decimal(value) if name == "working_time_rate" else value)
    _validate_terms(contract_type=contract.contract_type, start_date=contract.start_date, end_date=contract.end_date,
                    trial_end_date=contract.trial_end_date, rate=contract.working_time_rate, currency=contract.currency_code)
    _lock_employee(contract.employee.public_id)
    _check_overlap(contract.employee, contract.start_date, contract.end_date, exclude_id=contract.id)
    contract.version += 1
    contract.save()
    events.publish("contract.updated", aggregate_type="contract", aggregate_id=contract.id,
                   changes={"fields": sorted(k for k in fields if k in EDITABLE)})
    return contract


def _locked(contract: Contract) -> Contract:
    return Contract.objects.select_for_update().select_related("employee", "contract_type").get(pk=contract.pk)


@transaction.atomic
def add_salary(contract: Contract, *, actor, base_amount, period_unit: str, valid_from: date, reason: str = "") -> ContractSalary:
    """Brouillon : la rémunération initiale REMPLACE les lignes du brouillon (rien n'est encore en vigueur).
    Actif ou suspendu : avenant, ligne ajoutée à partir de `valid_from` ; la précédente est close la veille."""
    contract = _locked(contract)
    amount = Decimal(base_amount).quantize(Decimal("0.0001"))
    if amount < 0:
        _err("Le montant ne peut pas être négatif.", "amount_invalid")
    if period_unit not in dict(ContractSalary.UNITS):
        _err("Unité de période invalide.", "unit_invalid")
    if contract.status == "terminated":
        _err("Contrat terminé : rémunération figée.", "terminated")
    if valid_from < contract.start_date or (contract.end_date and valid_from > contract.end_date):
        _err("La date d'effet est hors de la période du contrat.", "salary_outside_contract")
    if contract.status == "draft":
        ContractSalary.objects.filter(contract=contract).delete()
        line = ContractSalary(contract=contract, base_amount=amount, period_unit=period_unit, valid_from=valid_from,
                              change_reason=reason or None, created_by=actor)
    else:
        current = ContractSalary.objects.select_for_update().filter(contract=contract, valid_to__isnull=True).first()
        if current is not None:
            if valid_from <= current.valid_from:
                _err("L'avenant doit prendre effet après la rémunération en vigueur.", "salary_not_after_current")
            current.valid_to = valid_from - timedelta(days=1)
            current.save(update_fields=["valid_to"])
        line = ContractSalary(contract=contract, base_amount=amount, period_unit=period_unit, valid_from=valid_from,
                              change_reason=reason or None, created_by=actor)
    line.save()
    # Le montant n'est JAMAIS publié dans l'outbox (donc ni dans l'audit) : seulement le fait et la date d'effet.
    events.publish("contract.salary_set", aggregate_type="contract", aggregate_id=contract.id,
                   changes={"valid_from": valid_from.isoformat(), "period_unit": period_unit})
    return line


@transaction.atomic
def activate(contract: Contract, *, actor) -> Contract:
    """Approbation : brouillon -> actif. Quatre yeux (approbateur != créateur) ; rémunération renseignée ; employé en poste."""
    contract = _locked(contract)
    if contract.status != "draft":
        _err("Seul un brouillon s'active.", "not_draft")
    if contract.created_by_id == actor.id:
        _err("Le contrat doit être approuvé par une autre personne que son créateur.", "separation_of_duties")
    employee = contract.employee
    if employee.status not in ("hired", "active", "suspended"):
        _err("L'employé doit être embauché pour activer son contrat.", "employee_not_hired")
    if employee.hire_date and contract.start_date < employee.hire_date:
        _err("Le contrat commence avant la date d'embauche.", "start_before_hire")
    if not contract.contract_type.is_active:
        _err("Ce type de contrat est désactivé.", "type_inactive")
    if not ContractSalary.objects.filter(contract=contract).exists():
        _err("Renseignez la rémunération avant d'activer le contrat.", "salary_required")
    _lock_employee(employee.public_id)
    _check_overlap(employee, contract.start_date, contract.end_date, exclude_id=contract.id)
    contract.status, contract.approved_by = "active", actor
    contract.version += 1
    contract.save()
    events.publish("contract.activated", aggregate_type="contract", aggregate_id=contract.id, changes={"approved_by": actor.id})
    return contract


def _simple(contract: Contract, source: tuple, target: str, event: str) -> Contract:
    contract = _locked(contract)
    if contract.status not in source:
        _err(f"Transition impossible : {contract.status} -> {target}.", "invalid_transition")
    contract.status = target
    contract.version += 1
    contract.save()
    events.publish(event, aggregate_type="contract", aggregate_id=contract.id)
    return contract


@transaction.atomic
def suspend(contract: Contract) -> Contract:
    return _simple(contract, ("active",), "suspended", "contract.suspended")


@transaction.atomic
def resume(contract: Contract) -> Contract:
    return _simple(contract, ("suspended",), "active", "contract.resumed")


@transaction.atomic
def terminate(contract: Contract, *, termination_date: date, reason: str, drop_future_salaries: bool = False) -> Contract:
    """Rupture : motif obligatoire ; la date de fin devient la date de rupture ; la rémunération en vigueur est close."""
    contract = _locked(contract)
    if contract.status not in ("active", "suspended"):
        _err("Seul un contrat actif ou suspendu peut être rompu.", "invalid_transition")
    if not reason.strip():
        _err("Le motif de rupture est obligatoire.", "reason_required")
    if termination_date < contract.start_date:
        _err("La date de rupture précède le début du contrat.", "dates_invalid")
    if contract.end_date is not None and termination_date > contract.end_date:
        _err("Le contrat est déjà arrivé à son terme à cette date.", "already_ended")
    if drop_future_salaries:  # sortie de l'employé : les rémunérations futures n'ont jamais pris effet, elles sont retirées
        ContractSalary.objects.filter(contract=contract, valid_from__gt=termination_date).delete()
    if ContractSalary.objects.filter(contract=contract, valid_from__gt=termination_date).exists():
        _err("Une rémunération prend effet après la date de rupture.", "salary_after_termination")
    # Clôt la rémunération en vigueur à la date de rupture, y compris une ligne dont la fin prévue (veille d'un avenant
    # retiré) la dépasse.
    ContractSalary.objects.filter(contract=contract).filter(
        Q(valid_to__isnull=True) | Q(valid_to__gt=termination_date)).update(valid_to=termination_date)
    contract.status, contract.end_date, contract.termination_reason = "terminated", termination_date, reason.strip()
    contract.version += 1
    contract.save()
    events.publish("contract.terminated", aggregate_type="contract", aggregate_id=contract.id,
                   changes={"termination_date": termination_date.isoformat()})
    return contract


@transaction.atomic
def cancel(contract: Contract, *, reason: str) -> Contract:
    """Annule un contrat qui n'a jamais pu produire d'effet (brouillon, ou débutant après la sortie de l'employé).
    Il passe à `terminated` avec une fin = début : l'historique est conservé, rien n'est supprimé."""
    contract = _locked(contract)
    if contract.status == "terminated":
        _err("Contrat déjà terminé.", "invalid_transition")
    if not reason.strip():
        _err("Le motif d'annulation est obligatoire.", "reason_required")
    contract.status, contract.end_date, contract.termination_reason = "terminated", contract.start_date, reason.strip()
    contract.trial_end_date = None
    contract.version += 1
    contract.save()
    events.publish("contract.cancelled", aggregate_type="contract", aggregate_id=contract.id)
    return contract


@transaction.atomic
def extend(contract: Contract, *, actor, new_end_date: date, reason: str) -> ContractAmendment:
    """Prolonge un contrat à durée déterminée en cours (avenant de durée, ajout seul). Les règles SOURCÉES du type
    s'appliquent (durée cumulée maximale, nombre de renouvellements) ; sans règle sourcée, rien n'est supposé."""
    contract = _locked(contract)
    if contract.status not in ("active", "suspended"):
        _err("Seul un contrat actif ou suspendu se prolonge.", "invalid_transition")
    if not contract.contract_type.is_fixed_term or contract.end_date is None:
        _err("Seul un contrat à durée déterminée se prolonge.", "not_fixed_term")
    if not reason.strip():
        _err("Le motif de prolongation est obligatoire.", "reason_required")
    if new_end_date <= contract.end_date:
        _err("La nouvelle date de fin doit être postérieure à la fin actuelle.", "extension_not_later")
    rules = enforced_rules(contract.contract_type)
    if "max_renewals" in rules and ContractAmendment.objects.filter(contract=contract, kind="extension").count() >= rules["max_renewals"]:
        _err(f"Nombre maximal de renouvellements atteint ({rules['max_renewals']}, règle sourcée du type).", "too_many_renewals")
    if "max_duration_months" in rules and new_end_date > _last_day(contract.start_date, rules["max_duration_months"]):
        _err(f"La durée cumulée dépasserait {rules['max_duration_months']} mois (règle sourcée du type).", "duration_too_long")
    _lock_employee(contract.employee.public_id)
    _check_overlap(contract.employee, contract.start_date, new_end_date, exclude_id=contract.id)
    amendment = ContractAmendment(contract=contract, previous_end_date=contract.end_date, new_end_date=new_end_date,
                                  reason=reason.strip(), created_by=actor)
    amendment.save()
    contract.end_date = new_end_date
    contract.version += 1
    contract.save()
    events.publish("contract.extended", aggregate_type="contract", aggregate_id=contract.id,
                   changes={"previous_end_date": amendment.previous_end_date.isoformat(), "new_end_date": new_end_date.isoformat()})
    return amendment


def on_employee_exited(*, employee, exit_date: date, reason: str = "", **_):
    """Gestionnaire du fait `employee.exited` : met fin à TOUS les contrats non terminés de l'employé, dans la même
    transaction que la sortie. Contrat arrivé à terme avant la sortie : inchangé ; contrat débutant après la sortie ou
    brouillon : annulé ; contrat en cours : rompu à la date de sortie (rémunérations futures retirées)."""
    motif = f"Sortie de l'employé{f' : {reason}' if reason else ''}"
    for contract in Contract.objects.filter(employee=employee).exclude(status="terminated"):
        if contract.status == "draft" or contract.start_date > exit_date:
            cancel(contract, reason=motif)
        elif contract.end_date is not None and contract.end_date <= exit_date:
            continue  # déjà arrivé à terme avant la sortie
        else:
            terminate(contract, termination_date=exit_date, reason=motif, drop_future_salaries=True)
