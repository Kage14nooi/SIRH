"""Erreurs métier de la paie : codes stables, traduisibles côté interface."""
from rest_framework import status

from apps.core.exceptions import DomainError


class InvalidTransition(DomainError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "payroll.invalid_transition"
    default_detail = "Cette opération n'est pas possible dans l'état actuel de l'exécution de paie."


class SeparationOfDuties(DomainError):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "payroll.separation_of_duties"
    default_detail = "Séparation des tâches : une même personne ne peut pas enchaîner préparation, approbation et paiement."


class RulesUnavailable(DomainError):
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    default_code = "payroll.rules_unavailable"
    default_detail = "Aucun jeu de règles utilisable pour ce pays et cette période."


class IntegrityViolation(DomainError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "payroll.integrity"
    default_detail = "Contrôle d'intégrité échoué : les données ne correspondent plus à l'empreinte enregistrée."


class CalculationFailed(DomainError):
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    default_code = "payroll.calculation_failed"
    default_detail = "Le calcul a produit des erreurs de validation ou de contrôle."

    def __init__(self, summary: dict):
        super().__init__()
        self.summary = summary


class IdempotencyConflict(DomainError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "payroll.idempotency_conflict"
    default_detail = "Cette clé d'idempotence a déjà servi pour une requête différente."


class RunLocked(DomainError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "payroll.run_locked"
    default_detail = "Exécution verrouillée : utilisez une régularisation sur la période suivante."


class PeriodInvalid(DomainError):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "payroll.period_invalid"
    default_detail = "Période de paie invalide."
