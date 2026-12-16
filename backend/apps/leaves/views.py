from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from . import permissions, selectors, services
from .models import LeaveRequest, LeaveType
from .serializers import (
    BalanceAdjustSerializer, BalanceSerializer, LeaveRequestCreateSerializer, LeaveRequestSerializer, LeaveTypeCreateSerializer,
    LeaveTypeSerializer, LeaveTypeUpdateSerializer,
)


class LeaveTypeListCreateView(ListAPIView):
    serializer_class = LeaveTypeSerializer
    required_permission = {"GET": permissions.TYPE_READ, "POST": permissions.TYPE_MANAGE}

    def get_queryset(self):
        return selectors.list_types()

    @extend_schema(request=LeaveTypeCreateSerializer, responses={201: LeaveTypeSerializer})
    def post(self, request):
        data = LeaveTypeCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(LeaveTypeSerializer(services.create_type(**data.validated_data)).data, status=201)


class LeaveTypeDetailView(APIView):
    required_permission = {"PATCH": permissions.TYPE_MANAGE}

    @extend_schema(request=LeaveTypeUpdateSerializer, responses=LeaveTypeSerializer)
    def patch(self, request, public_id):
        try:
            ltype = selectors.get_type(public_id)
        except LeaveType.DoesNotExist:
            raise NotFound()
        data = LeaveTypeUpdateSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        return Response(LeaveTypeSerializer(services.update_type(ltype, **data.validated_data)).data)


class RequestListCreateView(ListAPIView):
    scoped_read = True
    serializer_class = LeaveRequestSerializer
    required_permission = {"GET": permissions.REQUEST_READ, "POST": permissions.REQUEST_CREATE}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return LeaveRequest.unscoped.none()
        qs = selectors.visible_requests(self.request.user)
        status = self.request.query_params.get("status")
        return qs.filter(status=status) if status else qs

    @extend_schema(parameters=[OpenApiParameter("status", str, required=False)])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(request=LeaveRequestCreateSerializer, responses={201: LeaveRequestSerializer})
    def post(self, request):
        data = LeaveRequestCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        req = services.request_leave(actor=request.user, leave_type_public_id=v["leave_type"], start_date=v["start_date"],
                                     end_date=v["end_date"], days=v["days"], reason=v["reason"])
        return Response(LeaveRequestSerializer(selectors.get_own_request(request.user, req.public_id)).data, status=201)


class RequestCancelView(APIView):
    required_permission = permissions.REQUEST_CREATE

    @extend_schema(request=None, responses=LeaveRequestSerializer)
    def post(self, request, public_id):
        try:
            req = selectors.get_own_request(request.user, public_id)  # la demande d'un autre = 404
        except LeaveRequest.DoesNotExist:
            raise NotFound()
        services.cancel_request(req, actor=request.user)
        return Response(LeaveRequestSerializer(selectors.get_own_request(request.user, public_id)).data)


class BalanceListView(APIView):
    scoped_read = True
    required_permission = permissions.BALANCE_READ

    @extend_schema(parameters=[OpenApiParameter("employee", str, required=False)], responses=BalanceSerializer(many=True))
    def get(self, request):
        return Response(BalanceSerializer(selectors.balances(request.user, request.query_params.get("employee") or None), many=True).data)


class BalanceAdjustView(APIView):
    required_permission = permissions.BALANCE_MANAGE

    @extend_schema(request=BalanceAdjustSerializer, responses={201: BalanceSerializer(many=True)})
    def post(self, request):
        data = BalanceAdjustSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        services.adjust_balance(actor=request.user, employee_public_id=v["employee"], leave_type_public_id=v["leave_type"],
                                days=v["days"], reason=v["reason"], kind=v["kind"])
        return Response(BalanceSerializer(selectors.balances(request.user, v["employee"]), many=True).data, status=201)


class MyRequestListView(ListAPIView):
    """Mes demandes : self-service, sans lecture à périmètre."""

    serializer_class = LeaveRequestSerializer
    required_permission = permissions.REQUEST_CREATE

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return LeaveRequest.unscoped.none()
        qs = selectors.my_requests(self.request.user)
        status = self.request.query_params.get("status")
        return qs.filter(status=status) if status else qs

    @extend_schema(parameters=[OpenApiParameter("status", str, required=False)])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class MyBalanceListView(APIView):
    required_permission = permissions.REQUEST_CREATE

    @extend_schema(responses=BalanceSerializer(many=True))
    def get(self, request):
        return Response(BalanceSerializer(selectors.my_balances(request.user), many=True).data)
