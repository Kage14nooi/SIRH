import django_filters
from django.db.models import Q

from .models import Establishment


class EstablishmentFilter(django_filters.FilterSet):
    """Filtres déclarés explicitement : `Meta.fields` résoudrait les champs via le manager par
    défaut au chargement du module, ce que le TenantManager (échec fermé) interdit hors tenant."""

    status = django_filters.CharFilter(field_name="status")
    country_code = django_filters.CharFilter(field_name="country_code")
    search = django_filters.CharFilter(method="filter_search", label="Code ou nom contient")

    class Meta:
        model = Establishment
        fields: list[str] = []

    def filter_search(self, queryset, name, value):
        return queryset.filter(Q(code__icontains=value) | Q(name__icontains=value))
