"""Lectures de la paie, toujours scopées par le tenant courant (TenantManager)."""
from apps.localization.models import RuleSet

from .models import PayrollCalculation, PayrollEmployeeInput, PayrollPeriod, PayrollRun, Payslip


def list_periods():
    return PayrollPeriod.objects.order_by("-start_date")


def get_period(public_id) -> PayrollPeriod:
    return PayrollPeriod.objects.get(public_id=public_id)


def list_runs():
    return PayrollRun.objects.select_related("period", "rule_set").order_by("-created_at", "-id")


def get_run(public_id) -> PayrollRun:
    """DoesNotExist si absent OU d'un autre tenant (→ 404)."""
    return list_runs().get(public_id=public_id)


def list_payslips(run: PayrollRun):
    return Payslip.objects.filter(run=run).order_by("employee_ref")


def get_payslip(public_id) -> Payslip:
    return Payslip.objects.select_related("run").prefetch_related("lines").get(public_id=public_id)


def calculation_history(run: PayrollRun, employee_ref: int):
    return PayrollCalculation.objects.filter(run=run, employee_ref=employee_ref).order_by("-attempt")


def employee_inputs(run: PayrollRun):
    return PayrollEmployeeInput.objects.filter(period=run.period).order_by("employee_ref")


def list_rule_sets():
    """Jeux de règles (données GLOBALES, non tenant) : métadonnées seulement, jamais de valeur sensible."""
    return RuleSet.objects.order_by("country_code", "-version")
