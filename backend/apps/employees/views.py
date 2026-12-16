from django.contrib.auth import get_user_model
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import DomainError

from . import permissions, selectors, services
from .filters import EmployeeFilter
from .models import Employee, EmployeeSensitive
from .serializers import (
    AssignmentSerializer, AssignSerializer, EmployeeCreateSerializer, EmployeeDetailSerializer, EmployeeListSerializer,
    EmployeeUpdateSerializer, ExitSerializer, HireSerializer, LinkUserSerializer, SensitiveReadSerializer,
    SensitiveWriteSerializer,
)


def _visible(request, public_id) -> Employee:
    try:
        return selectors.get_visible_employee(request.user, public_id)
    except Employee.DoesNotExist:
        raise NotFound()


def _any(public_id) -> Employee:
    """Écritures : réservées aux droits d'entreprise (HR), donc pas de filtre de périmètre, mais toujours le tenant."""
    try:
        return selectors.get_employee(public_id)
    except Employee.DoesNotExist:
        raise NotFound()


def _detail(employee):
    ctx = {"assignments": selectors.current_assignments([employee.id])}
    return EmployeeDetailSerializer(employee, context=ctx).data


class EmployeeListCreateView(ListAPIView):
    scoped_read = True
    serializer_class = EmployeeListSerializer
    filterset_class = EmployeeFilter
    ordering_fields = ["matricule", "last_name", "first_name", "hire_date", "status"]
    required_permission = {"GET": permissions.EMPLOYEE_READ, "POST": permissions.EMPLOYEE_MANAGE}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):  # génération du schéma OpenAPI : pas d'utilisateur ni de tenant
            return Employee.unscoped.none()
        return selectors.visible_employees(self.request.user)

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        ctx = {**self.get_serializer_context(), "assignments": selectors.current_assignments([e.id for e in page])}
        return self.get_paginated_response(EmployeeListSerializer(page, many=True, context=ctx).data)

    @extend_schema(request=EmployeeCreateSerializer, responses={201: EmployeeDetailSerializer})
    def post(self, request):
        data = EmployeeCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(_detail(services.create_employee(**data.validated_data)), status=201)


class EmployeeDetailView(APIView):
    scoped_read = True
    required_permission = {"GET": permissions.EMPLOYEE_READ, "PATCH": permissions.EMPLOYEE_MANAGE}

    @extend_schema(responses=EmployeeDetailSerializer)
    def get(self, request, public_id):
        return Response(_detail(_visible(request, public_id)))

    @extend_schema(request=EmployeeUpdateSerializer, responses=EmployeeDetailSerializer)
    def patch(self, request, public_id):
        data = EmployeeUpdateSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        v = dict(data.validated_data)
        employee = services.update_employee(_any(public_id), expected_version=v.pop("version", None), **v)
        return Response(_detail(employee))


class _Action(APIView):
    required_permission = permissions.EMPLOYEE_MANAGE
    serializer_class = None

    def perform(self, employee, data):
        raise NotImplementedError

    def post(self, request, public_id):
        data = {}
        if self.serializer_class is not None:
            s = self.serializer_class(data=request.data)
            s.is_valid(raise_exception=True)
            data = s.validated_data
        return Response(_detail(self.perform(_any(public_id), data)))


class HireView(_Action):
    serializer_class = HireSerializer

    @extend_schema(request=HireSerializer, responses=EmployeeDetailSerializer)
    def post(self, request, public_id):
        return super().post(request, public_id)

    def perform(self, e, d):
        return services.hire(e, hire_date=d["hire_date"])


class ActivateView(_Action):
    @extend_schema(request=None, responses=EmployeeDetailSerializer)
    def post(self, request, public_id):
        return super().post(request, public_id)

    def perform(self, e, d):
        return services.activate(e)


class SuspendView(_Action):
    @extend_schema(request=None, responses=EmployeeDetailSerializer)
    def post(self, request, public_id):
        return super().post(request, public_id)

    def perform(self, e, d):
        return services.suspend(e)


class ExitView(_Action):
    serializer_class = ExitSerializer

    @extend_schema(request=ExitSerializer, responses=EmployeeDetailSerializer)
    def post(self, request, public_id):
        return super().post(request, public_id)

    def perform(self, e, d):
        return services.exit_employee(e, exit_date=d["exit_date"], reason=d.get("reason", ""))


class LinkUserView(_Action):
    serializer_class = LinkUserSerializer

    @extend_schema(request=LinkUserSerializer, responses=EmployeeDetailSerializer)
    def post(self, request, public_id):
        return super().post(request, public_id)

    def perform(self, e, d):
        user = get_user_model().objects.filter(email__iexact=d["email"]).first()
        if user is None:  # même réponse qu'un compte sans accès : on ne révèle pas quels comptes existent
            raise DomainError("Ce compte n'a pas d'accès actif dans l'entreprise.", code="employees.user_without_access")
        return services.link_user(e, user=user)


class AssignmentListCreateView(APIView):
    scoped_read = True
    required_permission = {"GET": permissions.EMPLOYEE_READ, "POST": permissions.EMPLOYEE_MANAGE}

    @extend_schema(responses=AssignmentSerializer(many=True))
    def get(self, request, public_id):
        employee = _visible(request, public_id)
        return Response(AssignmentSerializer(selectors.assignment_history(employee.id), many=True).data)

    @extend_schema(request=AssignSerializer, responses={201: AssignmentSerializer})
    def post(self, request, public_id):
        data = AssignSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        assignment = services.assign(_any(public_id), establishment_public_id=v["establishment"], department_public_id=v["department"],
                                     position_public_id=v["position"], manager_public_id=v.get("manager"), valid_from=v["valid_from"])
        return Response(AssignmentSerializer(selectors.current_assignment(assignment.employee_id)).data, status=201)


class SensitiveView(APIView):
    required_permission = {"GET": permissions.SENSITIVE_READ, "PUT": permissions.SENSITIVE_MANAGE}

    @extend_schema(responses=SensitiveReadSerializer)
    def get(self, request, public_id):
        employee = _visible(request, public_id)  # le périmètre d'employee.read reste exigé en plus du droit sensible
        record = EmployeeSensitive.objects.filter(employee=employee).first() or EmployeeSensitive()
        return Response(SensitiveReadSerializer(record).data)

    @extend_schema(request=SensitiveWriteSerializer, responses=SensitiveReadSerializer)
    def put(self, request, public_id):
        data = SensitiveWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        record = services.set_sensitive(_any(public_id), **{k: v[k] for k in ("national_id", "iban") if k in v})
        return Response(SensitiveReadSerializer(record).data)
