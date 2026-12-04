from rest_framework import status

from apps.core.exceptions import DomainError


class SeparationOfDuties(DomainError):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "attendance.separation_of_duties"
    default_detail = "Quatre yeux : la personne qui décide d'une correction ne peut pas être celle qui l'a demandée."


class InvalidState(DomainError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "attendance.invalid_state"
    default_detail = "Cette opération n'est pas possible dans l'état actuel."
