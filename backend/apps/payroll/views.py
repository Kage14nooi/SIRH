"""API de la paie. Vues fines : authentifier, autoriser (permission déclarée), appeler un service/selector.
Chaque action de cycle de vie exige sa PROPRE permission ; la séparation des personnes est faite par les services."""
import re

import django_filters
from django.http import Http404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.generics import ListAPIView, ListCreateAPIView, RetrieveAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import DomainError

from . import permissions as perms
from . import selectors, services
from .models import PayrollPeriod, PayrollRun, Payslip, PayslipLine
from .serializers import (
    CalculationSerializer, InputsSerializer, PaySerializer, PayslipDetailSerializer, PayslipSerializer,
    PeriodSerializer, RegularizationCreateSerializer, RejectSerializer, RuleSetSerializer, RunCreateSerializer,
    RunSerializer,
)

IDEMPOTENCY_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
IDEMPOTENCY_HEADER = OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER, required=True,
                                      description="8 à 64 caractères [A-Za-z0-9_-] ; un rejeu avec la même clé ne refait pas l'opération.")


def idempotency_key(request) -> str:
    key = request.headers.get("Idempotency-Key", "")
    if not IDEMPOTENCY_RE.match(key):
        raise DomainError("En-tête Idempotency-Key requis (8 à 64 caractères [A-Za-z0-9_-]).", code="payroll.idempotency_key_required")
    return key


def _get_run(public_id) -> PayrollRun:
    try:
        return selectors.get_run(public_id)
    except PayrollRun.DoesNotExist:
        raise Http404 from None


class RunFilter(django_filters.FilterSet):
    status = django_filters.CharFilter(field_name="status")
    is_simulation = django_filters.BooleanFilter(field_name="is_simulation")
    period = django_filters.UUIDFilter(field_name="period__public_id")

    class Meta:
        model = PayrollRun
        fields: list[str] = []


class PeriodListCreateView(ListCreateAPIView):
    serializer_class = PeriodSerializer
    required_permission = {"GET": perms.RUN_READ, "POST": perms.PERIOD_MANAGE}

    def get_queryset(self):
        return selectors.list_periods()

    def perform_create(self, serializer):
        serializer.instance = services.create_period(actor=self.request.user, **serializer.validated_data)


class RunListCreateView(ListCreateAPIView):
    serializer_class = RunSerializer
    filterset_class = RunFilter
    required_permission = {"GET": perms.RUN_READ, "POST": perms.RUN_PREPARE}

    def get_queryset(self):
        return selectors.list_runs()

    @extend_schema(request=RunCreateSerializer, parameters=[IDEMPOTENCY_HEADER], responses={201: RunSerializer, 200: RunSerializer})
    def post(self, request, *args, **kwargs):
        data = RunCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            period = selectors.get_period(data.validated_data["period"])
        except PayrollPeriod.DoesNotExist:
            raise DomainError("Période introuvable.", code="payroll.period_not_found") from None
        run, created = services.create_run(
            actor=request.user, period=period, is_simulation=data.validated_data["is_simulation"],
            idempotency_key=idempotency_key(request),
        )
        return Response(RunSerializer(selectors.get_run(run.public_id)).data, status=201 if created else 200)


class RunDetailView(RetrieveAPIView):
    serializer_class = RunSerializer
    required_permission = perms.RUN_READ
    lookup_field = "public_id"

    def get_queryset(self):
        return selectors.list_runs()


class RunInputsView(APIView):
    required_permission = {"GET": perms.CALCULATION_READ, "PUT": perms.RUN_PREPARE}

    @extend_schema(responses={200: {"type": "object"}})
    def get(self, request, public_id):
        run = _get_run(public_id)
        return Response({"employees": [{"employee_ref": i.employee_ref, **i.data} for i in selectors.employee_inputs(run)]})

    @extend_schema(request=InputsSerializer, responses={200: {"type": "object", "properties": {"employees": {"type": "integer"}}}})
    def put(self, request, public_id):
        data = InputsSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        count = services.set_employee_inputs(actor=request.user, run=_get_run(public_id), items=data.validated_data["employees"])
        return Response({"employees": count})


class _RunAction(APIView):
    """Action de cycle de vie : POST sans corps (sauf pay/reject), réponse = run mis à jour."""

    def respond(self, run):
        return Response(RunSerializer(selectors.get_run(run.public_id)).data)


class RunCalculateView(_RunAction):
    required_permission = perms.RUN_PREPARE

    @extend_schema(request=None, responses=RunSerializer)
    def post(self, request, public_id):
        return self.respond(services.calculate_run(actor=request.user, run=_get_run(public_id)))


class RunSubmitView(_RunAction):
    required_permission = perms.RUN_PREPARE

    @extend_schema(request=None, responses=RunSerializer)
    def post(self, request, public_id):
        return self.respond(services.submit_for_review(actor=request.user, run=_get_run(public_id)))


class RunApproveView(_RunAction):
    required_permission = perms.RUN_APPROVE

    @extend_schema(request=None, responses=RunSerializer)
    def post(self, request, public_id):
        return self.respond(services.approve_run(actor=request.user, run=_get_run(public_id)))


class RunRejectView(_RunAction):
    required_permission = perms.RUN_APPROVE

    @extend_schema(request=RejectSerializer, responses=RunSerializer)
    def post(self, request, public_id):
        data = RejectSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return self.respond(services.reject_run(actor=request.user, run=_get_run(public_id), reason=data.validated_data["reason"]))


class RunPayView(_RunAction):
    required_permission = perms.RUN_PAY

    @extend_schema(request=PaySerializer, parameters=[IDEMPOTENCY_HEADER], responses=RunSerializer)
    def post(self, request, public_id):
        data = PaySerializer(data=request.data)
        data.is_valid(raise_exception=True)
        run = _get_run(public_id)
        _payment, created = services.pay_run(
            actor=request.user, run=run, reference=data.validated_data["reference"], idempotency_key=idempotency_key(request)
        )
        response = self.respond(run)
        response.status_code = 200 if created else 200
        return response


class RunCloseView(_RunAction):
    required_permission = perms.RUN_CLOSE

    @extend_schema(request=None, responses=RunSerializer)
    def post(self, request, public_id):
        return self.respond(services.close_run(actor=request.user, run=_get_run(public_id)))


class RunPayslipsView(ListAPIView):
    serializer_class = PayslipSerializer
    required_permission = perms.PAYSLIP_READ

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):  # génération du schéma OpenAPI : pas de requête réelle
            return Payslip.unscoped.none()
        return selectors.list_payslips(_get_run(self.kwargs["public_id"]))


class PayslipDetailView(RetrieveAPIView):
    serializer_class = PayslipDetailSerializer
    required_permission = perms.PAYSLIP_READ
    lookup_field = "public_id"

    def get_queryset(self):
        return Payslip.objects.select_related("run").prefetch_related("lines")


class CalculationHistoryView(APIView):
    """Historique complet des calculs d'un salarié pour un run : entrées, règles, paramètres, trace, résultat."""

    required_permission = perms.CALCULATION_READ

    @extend_schema(responses=CalculationSerializer(many=True))
    def get(self, request, public_id, employee_ref):
        history = selectors.calculation_history(_get_run(public_id), employee_ref).select_related("rule_set")
        return Response(CalculationSerializer(history, many=True).data)


class RegularizationCreateView(APIView):
    required_permission = perms.RUN_PREPARE

    @extend_schema(request=RegularizationCreateSerializer, responses={201: {"type": "object", "properties": {"id": {"type": "integer"}}}})
    def post(self, request):
        data = RegularizationCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        try:
            line = PayslipLine.objects.select_related("payslip").get(id=v["original_line"])
            period = selectors.get_period(v["target_period"])
        except (PayslipLine.DoesNotExist, PayrollPeriod.DoesNotExist):
            raise Http404 from None
        reg = services.create_regularization(
            actor=request.user, original_line=line, target_period=period, kind=v["kind"], category=v["category"],
            amount=v["amount"], reason=v["reason"],
        )
        return Response({"id": reg.id}, status=status.HTTP_201_CREATED)


class RuleSetListView(ListAPIView):
    serializer_class = RuleSetSerializer
    required_permission = perms.RULESET_READ

    def get_queryset(self):
        return selectors.list_rule_sets()
