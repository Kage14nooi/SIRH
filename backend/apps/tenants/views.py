from drf_spectacular.utils import extend_schema
from rest_framework.generics import ListCreateAPIView, RetrieveAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from . import permissions, selectors, services
from .filters import EstablishmentFilter
from .models import Establishment
from .serializers import CompanySerializer, EstablishmentSerializer


class CurrentCompanyView(APIView):
    """Entreprise active (en-tête X-Company-Id)."""

    required_permission = permissions.COMPANY_READ

    @extend_schema(responses=CompanySerializer)
    def get(self, request):
        return Response(CompanySerializer(selectors.get_current_company()).data)


class EstablishmentListCreateView(ListCreateAPIView):
    serializer_class = EstablishmentSerializer
    filterset_class = EstablishmentFilter
    ordering_fields = ["code", "name", "created_at"]
    required_permission = {
        "GET": permissions.ESTABLISHMENT_READ,
        "POST": permissions.ESTABLISHMENT_CREATE,
    }

    def get_queryset(self):
        return selectors.list_establishments()

    def perform_create(self, serializer):
        serializer.instance = services.create_establishment(**serializer.validated_data)


class EstablishmentDetailView(RetrieveAPIView):
    serializer_class = EstablishmentSerializer
    required_permission = permissions.ESTABLISHMENT_READ
    lookup_field = "public_id"
    lookup_url_kwarg = "public_id"

    def get_queryset(self):
        return Establishment.objects.all()  # scopé tenant : autre tenant => 404
