"""Écritures de la paie : cycle de vie d'une exécution (run).

    draft ──calculate──▶ calculated ──submit──▶ in_review ──approve──▶ approved ──pay──▶ paid ──close──▶ closed
      ▲                                              │
      └──────────────────── reject ──────────────────┘

Garanties (testées) :
- séparation des tâches : préparateur ≠ approbateur ≠ payeur, imposée par le service ET par la base (CHECK) ;
- chaque transition est atomique et à verrou optimiste (`version`) : deux approbations simultanées, une seule gagne ;
- un calcul fige ses entrées (instantané + empreinte), la version et l'empreinte des règles ; l'approbation les revérifie ;
- l'historique des calculs est append-only ; une exécution approuvée/payée/clôturée est immuable ;
- aucune règle fictive ou non validée dans une paie officielle ; jamais de valeur légale inventée.
"""
import calendar
from datetime import date
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import F, Sum
from django.utils import timezone

from apps.core import events
from apps.core.exceptions import DomainError
from apps.core.tenant_context import require_tenant_id
from apps.localization import services as rules_services
from apps.localization.services import RuleSetIntegrityError, RuleSetUnavailable
from apps.tenants.selectors import get_current_company

from .engine.calculator import calculate
from .engine.hashing import checksum
from .engine.types import EngineInputError, inputs_to_dict, parse_inputs
from .errors import (
    CalculationFailed, IdempotencyConflict, IntegrityViolation, InvalidTransition, PeriodInvalid, RulesUnavailable,
    SeparationOfDuties,
)
from .models import (
    PayrollCalculation, PayrollEmployeeInput, PayrollInputSnapshot, PayrollPayment, PayrollPeriod, PayrollRegularization,
    PayrollRun, Payslip, PayslipLine,
)

CALCULABLE = ("draft", "calculated")


# ------------------------------------------------------------------ Périodes

@transaction.atomic
def create_period(*, actor, start_date: date, end_date: date) -> PayrollPeriod:
    """Seules les périodes MENSUELLES civiles sont supportées : les plafonds du jeu de règles sont exprimés par mois,
    et leur conversion vers une autre périodicité est une règle légale à sourcer, pas à deviner."""
    last_day = calendar.monthrange(start_date.year, start_date.month)[1]
    if start_date.day != 1 or end_date != date(start_date.year, start_date.month, last_day):
        raise PeriodInvalid("Période mensuelle civile requise (du 1er au dernier jour du mois).")
    if PayrollPeriod.objects.filter(start_date__lte=end_date, end_date__gte=start_date).exists():
        raise PeriodInvalid("Cette période en chevauche une autre.")
    period = PayrollPeriod.objects.create(start_date=start_date, end_date=end_date)
    events.publish("payroll.period.created", aggregate_type="payroll_period", aggregate_id=period.id,
                   changes={"start": start_date.isoformat(), "end": end_date.isoformat()})
    return period


# ------------------------------------------------------------------ Exécutions

@transaction.atomic
def create_run(*, actor, period: PayrollPeriod, is_simulation: bool, idempotency_key: str) -> tuple[PayrollRun, bool]:
    """Crée une exécution et FIGE la version de règles. Retourne (run, created). Idempotent sur la clé fournie."""
    existing = PayrollRun.objects.filter(idempotency_key=idempotency_key).first()
    if existing:
        if existing.period_id != period.id or existing.is_simulation != is_simulation or existing.created_by_id != actor.id:
            raise IdempotencyConflict()
        return existing, False
    if period.status != "open":
        raise PeriodInvalid("Période close : utilisez une régularisation sur une période ouverte.")
    country = get_current_company().country_code
    try:
        # Paie officielle : UNIQUEMENT un jeu validé, non fictif. Simulation : brouillons et exemples fictifs acceptés.
        rule_set = rules_services.resolve_rule_set(country, period.end_date, allow_unvalidated=is_simulation)
    except RuleSetUnavailable as exc:
        raise RulesUnavailable(str(exc)) from exc
    run = PayrollRun.objects.create(
        period=period, rule_set=rule_set, is_simulation=is_simulation, idempotency_key=idempotency_key, created_by=actor
    )
    events.publish("payroll.run.created", aggregate_type="payroll_run", aggregate_id=run.id,
                   changes={"period": period.id, "simulation": is_simulation, "rule_set": str(rule_set)})
    return run, True


@transaction.atomic
def set_employee_inputs(*, actor, run: PayrollRun, items: list[dict]) -> int:
    """Saisie des éléments de paie (en attendant les modules Contrats/Congés/Présences). Remplace la saisie de la période.
    Validation COMPLÈTE par le moteur : une entrée invalide est refusée ici, jamais découverte au calcul."""
    run = _lock(run)
    if run.status not in CALCULABLE:
        raise InvalidTransition()
    rules = _rules_for(run)
    problems: dict[int, list[str]] = {}
    seen: set[int] = set()
    for item in items:
        merged = _complete(item, run, rules.currency)
        try:
            parsed = parse_inputs(merged)
            calculate(parsed, rules)  # essai à blanc : traitement de catégories, paliers, devise…
        except EngineInputError as exc:
            problems[item.get("employee_ref", 0)] = exc.problems
            continue
        if parsed.employee_ref in seen:
            problems[parsed.employee_ref] = ["salarié en double dans la saisie"]
        seen.add(parsed.employee_ref)
    if problems:
        raise CalculationFailed({str(k): v for k, v in problems.items()})
    PayrollEmployeeInput.objects.filter(period=run.period).delete()
    for item in items:
        data = {k: v for k, v in item.items() if k not in ("period_start", "period_end", "currency", "regularizations")}
        PayrollEmployeeInput.objects.create(period=run.period, employee_ref=item["employee_ref"], data=_jsonable(data), created_by=actor)
    if run.status == "calculated":  # les entrées ont changé : le calcul précédent n'est plus valable
        _transition(run, "calculated", "draft", calculated_at=None)
    events.publish("payroll.inputs.set", aggregate_type="payroll_run", aggregate_id=run.id, changes={"employees": len(items)})
    return len(items)


def calculate_run(*, actor, run: PayrollRun) -> PayrollRun:
    """Fige les entrées, calcule chaque salarié, enregistre l'historique et les bulletins. Tout ou rien : si UN salarié
    échoue (entrée invalide ou contrôle bloquant), AUCUN bulletin n'est produit et `error_summary` le détaille."""
    run = _lock_read(run)
    if run.status not in CALCULABLE:
        raise InvalidTransition()
    rules = _rules_for(run)
    _assert_rules_allowed(run)

    rows = list(PayrollEmployeeInput.objects.filter(period=run.period).order_by("employee_ref"))
    if not rows:
        raise CalculationFailed({"inputs": ["aucune saisie pour cette période"]})

    results, errors = [], {}
    for row in rows:
        reg = _pending_regularizations(run, row.employee_ref)
        merged = _complete({**row.data, "employee_ref": row.employee_ref, "regularizations": reg}, run, rules.currency)
        try:
            parsed = parse_inputs(merged)
            result = calculate(parsed, rules)
        except EngineInputError as exc:
            errors[str(row.employee_ref)] = exc.problems
            continue
        blocking = [c.message for c in result.controls if c.severity == "error"]
        if blocking:
            errors[str(row.employee_ref)] = blocking
            continue
        results.append((parsed, result))
    if errors:
        PayrollRun.objects.filter(pk=run.pk).update(error_summary=errors)
        raise CalculationFailed(errors)

    with transaction.atomic():
        run = _lock(run)
        if run.status not in CALCULABLE:
            raise InvalidTransition()
        run.snapshots.all().delete()
        run.payslips.all().delete()  # remplacement : l'historique de calcul, lui, est conservé
        now = timezone.now()
        for parsed, result in results:
            inputs_dict = inputs_to_dict(parsed)
            PayrollInputSnapshot.objects.create(run=run, employee_ref=parsed.employee_ref, inputs=inputs_dict, checksum=result.inputs_checksum)
            attempt = (PayrollCalculation.objects.filter(run=run, employee_ref=parsed.employee_ref).count()) + 1
            calc = PayrollCalculation.objects.create(
                run=run, employee_ref=parsed.employee_ref, attempt=attempt, period_start=parsed.period_start,
                period_end=parsed.period_end, inputs=inputs_dict, inputs_checksum=result.inputs_checksum,
                rule_set=run.rule_set, rules_checksum=result.rules_checksum, engine_version=result.engine_version,
                parameters=result.parameters, trace=_jsonable(list(result.trace)), lines=_jsonable([_line_dict(ln) for ln in result.lines]),
                totals=_jsonable(result.totals.__dict__), controls=[c.__dict__ for c in result.controls],
                has_errors=result.has_errors, created_by=actor,
            )
            slip = Payslip.objects.create(
                run=run, employee_ref=parsed.employee_ref, currency_code=parsed.currency, gross_amount=result.totals.gross,
                net_amount=result.totals.net, employer_cost=result.totals.employer_cost, calculation=calc,
            )
            _persist_lines(slip, result)
        PayrollRun.objects.filter(pk=run.pk).update(error_summary=None)
        _transition(run, run.status, "calculated", calculated_at=now)
        events.publish("payroll.run.calculated", aggregate_type="payroll_run", aggregate_id=run.id,
                       changes={"employees": len(results), "simulation": run.is_simulation})
    run.refresh_from_db()
    return run


@transaction.atomic
def submit_for_review(*, actor, run: PayrollRun) -> PayrollRun:
    run = _lock(run)
    if run.is_simulation or run.status != "calculated":
        raise InvalidTransition("Seule une exécution OFFICIELLE calculée peut être soumise à revue.")
    _transition(run, "calculated", "in_review", submitted_at=timezone.now())
    events.publish("payroll.run.submitted", aggregate_type="payroll_run", aggregate_id=run.id)
    return run


@transaction.atomic
def reject_run(*, actor, run: PayrollRun, reason: str) -> PayrollRun:
    run = _lock(run)
    if run.status != "in_review":
        raise InvalidTransition()
    if not reason.strip():
        raise DomainError("Un motif de rejet est requis.", code="payroll.reject_reason_required")
    _transition(run, "in_review", "draft", reject_reason=reason.strip()[:500], submitted_at=None, calculated_at=None)
    events.publish("payroll.run.rejected", aggregate_type="payroll_run", aggregate_id=run.id, changes={"reason_given": True})
    return run


@transaction.atomic
def approve_run(*, actor, run: PayrollRun) -> PayrollRun:
    """Approbation par une personne DIFFÉRENTE du préparateur, après revérification d'intégrité des entrées,
    des résultats et des règles (rien n'a été altéré entre le calcul et l'approbation)."""
    run = _lock(run)
    if run.status != "in_review" or run.is_simulation:
        raise InvalidTransition()
    if actor.id == run.created_by_id:
        raise SeparationOfDuties("Le préparateur ne peut pas approuver sa propre paie.")
    _verify_run_integrity(run)
    try:
        _transition(run, "in_review", "approved", approved_by=actor, approved_at=timezone.now())
    except IntegrityError as exc:  # unicité du run officiel par période
        raise InvalidTransition("Une autre exécution officielle est déjà approuvée pour cette période.") from exc
    PayrollRegularization.objects.filter(target_period=run.period, applied_run__isnull=True).update(applied_run=run)
    events.publish("payroll.run.approved", aggregate_type="payroll_run", aggregate_id=run.id)
    return run


@transaction.atomic
def pay_run(*, actor, run: PayrollRun, reference: str, idempotency_key: str) -> tuple[PayrollPayment, bool]:
    """Paiement par une TROISIÈME personne (≠ préparateur, ≠ approbateur). Idempotent : un rejeu ne paie pas deux fois."""
    run = _lock(run)
    existing = PayrollPayment.objects.filter(idempotency_key=idempotency_key).first()
    if existing:
        if existing.run_id != run.id:
            raise IdempotencyConflict()
        return existing, False
    if run.status != "approved":
        raise InvalidTransition()
    if actor.id in (run.created_by_id, run.approved_by_id):
        raise SeparationOfDuties("Le paiement doit être exécuté par une personne distincte du préparateur et de l'approbateur.")
    if not reference.strip():
        raise DomainError("Une référence de paiement est requise.", code="payroll.payment_reference_required")
    _verify_run_integrity(run)
    total = run.payslips.aggregate(total=Sum("net_amount"))["total"] or Decimal("0")
    currency = get_current_company().payroll_currency_code
    payment = PayrollPayment.objects.create(
        run=run, amount=total, currency_code=currency, reference=reference.strip()[:100], idempotency_key=idempotency_key, paid_by=actor
    )
    _transition(run, "approved", "paid", paid_by=actor, paid_at=timezone.now())
    events.publish("payroll.run.paid", aggregate_type="payroll_run", aggregate_id=run.id,
                   changes={"amount": str(total), "currency": currency})
    return payment, True


@transaction.atomic
def close_run(*, actor, run: PayrollRun) -> PayrollRun:
    run = _lock(run)
    if run.status != "paid":
        raise InvalidTransition()
    _transition(run, "paid", "closed", closed_at=timezone.now())
    PayrollPeriod.objects.filter(pk=run.period_id).update(status="closed")
    events.publish("payroll.run.closed", aggregate_type="payroll_run", aggregate_id=run.id)
    return run


# ------------------------------------------------------------------ Régularisations

@transaction.atomic
def create_regularization(*, actor, original_line: PayslipLine, target_period: PayrollPeriod, kind: str, category: str,
                          amount: Decimal, reason: str) -> PayrollRegularization:
    """Corrige une ligne d'une exécution CLOSE dans une période OUVERTE. L'original n'est jamais réécrit."""
    run_status = PayrollRun.objects.filter(pk=original_line.payslip.run_id).values_list("status", flat=True).first()
    if run_status != "closed":
        raise InvalidTransition("Seule une ligne d'une exécution CLÔTURÉE se régularise (sinon, recalculer).")
    if target_period.status != "open":
        raise PeriodInvalid("La période cible doit être ouverte.")
    if not reason.strip():
        raise DomainError("Un motif est requis.", code="payroll.reason_required")
    reg = PayrollRegularization.objects.create(
        employee_ref=original_line.payslip.employee_ref, original_line=original_line, target_period=target_period,
        kind=kind, category=category, amount=amount, reason=reason.strip()[:500], created_by=actor,
    )
    events.publish("payroll.regularization.created", aggregate_type="payroll_regularization", aggregate_id=reg.id,
                   changes={"original_line": original_line.id})
    return reg


# ------------------------------------------------------------------ Internes

def _lock(run: PayrollRun) -> PayrollRun:
    """Relit la ligne avec verrou (select_for_update) : sérialise les transitions concurrentes."""
    require_tenant_id()
    return PayrollRun.objects.select_for_update().get(pk=run.pk)


def _lock_read(run: PayrollRun) -> PayrollRun:
    return PayrollRun.objects.get(pk=run.pk)


def _transition(run: PayrollRun, from_status: str, to_status: str, **fields) -> None:
    """UPDATE ... WHERE status = from AND version = lu : atomique et protégé contre les doubles appels."""
    updated = PayrollRun.objects.filter(pk=run.pk, status=from_status, version=run.version).update(
        status=to_status, version=F("version") + 1, **fields
    )
    if updated != 1:
        raise InvalidTransition("L'exécution a changé entre-temps : rechargez et recommencez.")
    run.refresh_from_db()


def _rules_for(run: PayrollRun):
    """Règles du moteur pour ce run, avec contrôle d'empreinte (un jeu validé altéré est refusé)."""
    try:
        return rules_services.verify_integrity(run.rule_set)
    except RuleSetIntegrityError as exc:
        raise IntegrityViolation(str(exc)) from exc


def _assert_rules_allowed(run: PayrollRun) -> None:
    rs = run.rule_set
    if not run.is_simulation and (rs.is_fictional or rs.status != "validated" or rs.payroll_status != "validated"):
        raise RulesUnavailable("Paie officielle impossible : jeu de règles non validé ou fictif.")


def _complete(item: dict, run: PayrollRun, currency: str) -> dict:
    """Ajoute à une saisie ce que le système impose (période, devise) : la saisie ne peut pas les contredire."""
    merged = {k: v for k, v in item.items()}
    merged.update(period_start=run.period.start_date.isoformat(), period_end=run.period.end_date.isoformat(), currency=currency)
    merged.setdefault("regularizations", [])
    return _jsonable(merged)


def _jsonable(value):
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


def _line_dict(ln) -> dict:
    return {k: getattr(ln, k) for k in ("code", "label", "kind", "category", "amount", "base_amount", "rate", "rule_ref", "regularizes_line_id")}


def _pending_regularizations(run: PayrollRun, employee_ref: int) -> list[dict]:
    regs = PayrollRegularization.objects.filter(target_period=run.period, employee_ref=employee_ref, applied_run__isnull=True)
    return [
        {"code": f"REG{r.id}", "label": f"Régularisation : {r.original_line.label}", "kind": r.kind, "category": r.category,
         "amount": format(r.amount, "f"), "reason": r.reason, "original_line_id": r.original_line_id}
        for r in regs.select_related("original_line")
    ]


def _persist_lines(slip: Payslip, result) -> None:
    for n, ln in enumerate(result.lines, start=1):
        PayslipLine.objects.create(
            payslip=slip, line_no=n, code=ln.code, label=ln.label, kind=ln.kind, category=ln.category,
            base_amount=ln.base_amount, rate=ln.rate, amount=ln.amount, rule_ref=ln.rule_ref,
            regularizes_line_id=ln.regularizes_line_id,
        )


def _verify_run_integrity(run: PayrollRun) -> None:
    """Rien ne doit avoir changé entre le calcul et l'approbation / le paiement."""
    try:
        rules_services.verify_integrity(run.rule_set)
    except RuleSetIntegrityError as exc:
        raise IntegrityViolation(str(exc)) from exc
    snapshots = {s.employee_ref: s for s in run.snapshots.all()}
    payslips = list(run.payslips.select_related("calculation"))
    if not payslips or set(snapshots) != {p.employee_ref for p in payslips}:
        raise IntegrityViolation("Bulletins et instantanés incohérents.")
    for slip in payslips:
        calc, snap = slip.calculation, snapshots[slip.employee_ref]
        if checksum(snap.inputs) != snap.checksum or snap.checksum != calc.inputs_checksum:
            raise IntegrityViolation(f"Entrées du salarié {slip.employee_ref} altérées depuis le calcul.")
        if calc.rules_checksum != run.rule_set.rules_checksum and run.rule_set.status == "validated":
            raise IntegrityViolation(f"Règles du salarié {slip.employee_ref} différentes de la version validée.")
        if Decimal(calc.totals["net"]) != slip.net_amount or Decimal(calc.totals["gross"]) != slip.gross_amount:
            raise IntegrityViolation(f"Bulletin du salarié {slip.employee_ref} différent du calcul enregistré.")
        lines_net = slip.lines.exclude(kind="contribution_employer").aggregate(total=Sum("amount"))["total"] or Decimal("0")
        if abs(lines_net - slip.net_amount) > Decimal("0.0003"):
            raise IntegrityViolation(f"Lignes du bulletin {slip.employee_ref} ne somment pas au net.")
