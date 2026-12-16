from drf_spectacular.utils import extend_schema
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from . import permissions, selectors, services
from .filters import DepartmentFilter, PositionFilter
from .models import Department, JobPosition
from .serializers import (
    DepartmentCreateSerializer, DepartmentSerializer, DepartmentUpdateSerializer,
    PositionCreateSerializer, PositionSerializer, PositionUpdateSerializer,
)


def _404(model, public_id, getter):
    from rest_framework.exceptions import NotFound

    try:
        return getter(public_id)
    except model.DoesNotExist:
        raise NotFound()


class DepartmentListCreateView(ListAPIView):
    serializer_class = DepartmentSerializer
    filterset_class = DepartmentFilter
    ordering_fields = ["code", "name"]
    required_permission = {"GET": permissions.DEPARTMENT_READ, "POST": permissions.DEPARTMENT_MANAGE}

    def get_queryset(self):
        return selectors.list_departments()

    @extend_schema(request=DepartmentCreateSerializer, responses={201: DepartmentSerializer})
    def post(self, request):
        data = DepartmentCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        department = services.create_department(code=v["code"], name=v["name"], establishment_public_id=v.get("establishment"),
                                                parent_public_id=v.get("parent"))
        return Response(DepartmentSerializer(selectors.get_department(department.public_id)).data, status=201)


class DepartmentDetailView(APIView):
    required_permission = {"GET": permissions.DEPARTMENT_READ, "PATCH": permissions.DEPARTMENT_MANAGE}

    @extend_schema(responses=DepartmentSerializer)
    def get(self, request, public_id):
        return Response(DepartmentSerializer(_404(Department, public_id, selectors.get_department)).data)

    @extend_schema(request=DepartmentUpdateSerializer, responses=DepartmentSerializer)
    def patch(self, request, public_id):
        department = _404(Department, public_id, selectors.get_department)
        data = DepartmentUpdateSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        department = services.update_department(
            department, name=v.get("name"),
            establishment_public_id=v["establishment"] if "establishment" in v else ...,
            parent_public_id=v["parent"] if "parent" in v else ...,
        )
        if "is_active" in v:
            department = services.set_department_active(department, v["is_active"])
        return Response(DepartmentSerializer(selectors.get_department(department.public_id)).data)


class PositionListCreateView(ListAPIView):
    serializer_class = PositionSerializer
    filterset_class = PositionFilter
    ordering_fields = ["code", "title"]
    required_permission = {"GET": permissions.POSITION_READ, "POST": permissions.POSITION_MANAGE}

    def get_queryset(self):
        return selectors.list_positions()

    @extend_schema(request=PositionCreateSerializer, responses={201: PositionSerializer})
    def post(self, request):
        data = PositionCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(PositionSerializer(services.create_position(**data.validated_data)).data, status=201)


class PositionDetailView(APIView):
    required_permission = {"GET": permissions.POSITION_READ, "PATCH": permissions.POSITION_MANAGE}

    @extend_schema(responses=PositionSerializer)
    def get(self, request, public_id):
        return Response(PositionSerializer(_404(JobPosition, public_id, selectors.get_position)).data)

    @extend_schema(request=PositionUpdateSerializer, responses=PositionSerializer)
    def patch(self, request, public_id):
        position = _404(JobPosition, public_id, selectors.get_position)
        data = PositionUpdateSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        return Response(PositionSerializer(services.update_position(position, **data.validated_data)).data)
