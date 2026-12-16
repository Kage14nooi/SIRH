from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from . import permissions, selectors, services
from .filters import ContractFilter
from .models import Contract, ContractAmendment, ContractType
from .serializers import (
    AmendmentSerializer, CancelSerializer, ContractCreateSerializer, ContractSerializer, ContractTypeCreateSerializer, ContractTypeSerializer,
    ExtendSerializer, RuleSerializer, RuleWriteSerializer,
    ContractTypeUpdateSerializer, ContractUpdateSerializer, SalarySerializer, SalaryWriteSerializer, TerminateSerializer,
)


def _contract(request, public_id, code=permissions.CONTRACT_READ):
    try:
        return selectors.get_visible_contract(request.user, public_id, code)
    except Contract.DoesNotExist:
        raise NotFound()


def _any(public_id) -> Contract:
    try:
        return selectors.get_contract(public_id)
    except Contract.DoesNotExist:
        raise NotFound()


class ContractTypeListCreateView(ListAPIView):
    serializer_class = ContractTypeSerializer
    required_permission = {"GET": permissions.TYPE_READ, "POST": permissions.TYPE_MANAGE}

    def get_queryset(self):
        return selectors.list_types()

    @extend_schema(request=ContractTypeCreateSerializer, responses={201: ContractTypeSerializer})
    def post(self, request):
        data = ContractTypeCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(ContractTypeSerializer(services.create_type(**data.validated_data)).data, status=201)


class ContractTypeDetailView(APIView):
    required_permission = {"PATCH": permissions.TYPE_MANAGE}

    @extend_schema(request=ContractTypeUpdateSerializer, responses=ContractTypeSerializer)
    def patch(self, request, public_id):
        try:
            ctype = selectors.get_type(public_id)
        except ContractType.DoesNotExist:
            raise NotFound()
        data = ContractTypeUpdateSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        return Response(ContractTypeSerializer(services.update_type(ctype, **data.validated_data)).data)


class ContractListCreateView(ListAPIView):
    scoped_read = True
    serializer_class = ContractSerializer
    filterset_class = ContractFilter
    ordering_fields = ["start_date", "end_date", "status"]
    required_permission = {"GET": permissions.CONTRACT_READ, "POST": permissions.CONTRACT_MANAGE}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Contract.unscoped.none()
        return selectors.visible_contracts(self.request.user)

    @extend_schema(request=ContractCreateSerializer, responses={201: ContractSerializer})
    def post(self, request):
        data = ContractCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        contract = services.create_contract(
            actor=request.user, employee_public_id=v["employee"], establishment_public_id=v["establishment"],
            contract_type_public_id=v["contract_type"], position_public_id=v.get("position"), start_date=v["start_date"],
            end_date=v.get("end_date"), trial_end_date=v.get("trial_end_date"),
            **{k: v[k] for k in ("working_time_rate", "currency_code") if k in v})
        return Response(ContractSerializer(selectors.get_contract(contract.public_id)).data, status=201)


class ContractDetailView(APIView):
    scoped_read = True
    required_permission = {"GET": permissions.CONTRACT_READ, "PATCH": permissions.CONTRACT_MANAGE}

    @extend_schema(responses=ContractSerializer)
    def get(self, request, public_id):
        return Response(ContractSerializer(_contract(request, public_id)).data)

    @extend_schema(request=ContractUpdateSerializer, responses=ContractSerializer)
    def patch(self, request, public_id):
        data = ContractUpdateSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        v = dict(data.validated_data)
        services.update_draft(_any(public_id), expected_version=v.pop("version", None), **v)
        return Response(ContractSerializer(selectors.get_contract(public_id)).data)


class _Transition(APIView):
    required_permission = permissions.CONTRACT_MANAGE
    body = None

    def run(self, request, contract, data):
        raise NotImplementedError

    def post(self, request, public_id):
        data = {}
        if self.body is not None:
            s = self.body(data=request.data)
            s.is_valid(raise_exception=True)
            data = s.validated_data
        self.run(request, _any(public_id), data)
        return Response(ContractSerializer(selectors.get_contract(public_id)).data)


class ActivateView(_Transition):
    required_permission = permissions.CONTRACT_APPROVE

    @extend_schema(request=None, responses=ContractSerializer)
    def post(self, request, public_id):
        return super().post(request, public_id)

    def run(self, request, contract, data):
        services.activate(contract, actor=request.user)


class SuspendView(_Transition):
    @extend_schema(request=None, responses=ContractSerializer)
    def post(self, request, public_id):
        return super().post(request, public_id)

    def run(self, request, contract, data):
        services.suspend(contract)


class ResumeView(_Transition):
    @extend_schema(request=None, responses=ContractSerializer)
    def post(self, request, public_id):
        return super().post(request, public_id)

    def run(self, request, contract, data):
        services.resume(contract)


class TerminateView(_Transition):
    body = TerminateSerializer

    @extend_schema(request=TerminateSerializer, responses=ContractSerializer)
    def post(self, request, public_id):
        return super().post(request, public_id)

    def run(self, request, contract, data):
        services.terminate(contract, termination_date=data["termination_date"], reason=data["reason"])


class SalaryView(APIView):
    """Rémunération : droit propre et sensible, en plus du périmètre de lecture du contrat."""

    scoped_read = True
    required_permission = {"GET": permissions.SALARY_READ, "POST": permissions.SALARY_MANAGE}

    @extend_schema(responses=SalarySerializer(many=True))
    def get(self, request, public_id):
        contract = _contract(request, public_id, permissions.SALARY_READ)
        return Response(SalarySerializer(selectors.salaries(contract.id), many=True).data)

    @extend_schema(request=SalaryWriteSerializer, responses={201: SalarySerializer})
    def post(self, request, public_id):
        data = SalaryWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        line = services.add_salary(_any(public_id), actor=request.user, base_amount=v["base_amount"], period_unit=v["period_unit"],
                                   valid_from=v["valid_from"], reason=v.get("reason", ""))
        return Response(SalarySerializer(line).data, status=201)


class TypeRulesView(APIView):
    """Règles d'un type : saisies par l'entreprise AVEC leur source ; seules les règles `sourced`/`validated` s'appliquent."""

    required_permission = {"GET": permissions.TYPE_READ, "PUT": permissions.TYPE_MANAGE, "DELETE": permissions.TYPE_MANAGE}

    def _type(self, public_id):
        try:
            return selectors.get_type(public_id)
        except ContractType.DoesNotExist:
            raise NotFound()

    @extend_schema(responses=RuleSerializer(many=True))
    def get(self, request, public_id):
        return Response(RuleSerializer(self._type(public_id).rules.order_by("kind"), many=True).data)

    @extend_schema(request=RuleWriteSerializer, responses=RuleSerializer)
    def put(self, request, public_id):
        data = RuleWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(RuleSerializer(services.set_rule(self._type(public_id), **data.validated_data)).data)

    @extend_schema(parameters=[OpenApiParameter("kind", str, required=True)], responses={204: None})
    def delete(self, request, public_id):
        services.remove_rule(self._type(public_id), kind=request.query_params.get("kind", ""))
        return Response(status=204)


class ExtendView(_Transition):
    body = ExtendSerializer

    @extend_schema(request=ExtendSerializer, responses=ContractSerializer)
    def post(self, request, public_id):
        return super().post(request, public_id)

    def run(self, request, contract, data):
        services.extend(contract, actor=request.user, new_end_date=data["new_end_date"], reason=data["reason"])


class CancelView(_Transition):
    body = CancelSerializer

    @extend_schema(request=CancelSerializer, responses=ContractSerializer)
    def post(self, request, public_id):
        return super().post(request, public_id)

    def run(self, request, contract, data):
        services.cancel(contract, reason=data["reason"])


class AmendmentsView(APIView):
    scoped_read = True
    required_permission = permissions.CONTRACT_READ

    @extend_schema(responses=AmendmentSerializer(many=True))
    def get(self, request, public_id):
        contract = _contract(request, public_id)
        return Response(AmendmentSerializer(ContractAmendment.objects.filter(contract=contract).order_by("-created_at", "-id"), many=True).data)
