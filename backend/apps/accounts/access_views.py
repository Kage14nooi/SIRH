"""Rôles, accès et catalogue de permissions de l'entreprise active."""
import django_filters
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import DomainError

from . import access_services, permissions, selectors
from .models import AccessRole, Membership, Permission
from .serializers import (
    InviteSerializer,
    MembershipSerializer,
    MembershipUpdateSerializer,
    PermissionSerializer,
    RoleSerializer,
    RoleWriteSerializer,
)


class MembershipFilter(django_filters.FilterSet):
    # Filtres explicites : voir tenants/filters.py (pas de résolution via le manager au chargement).
    status = django_filters.CharFilter(field_name="status")
    scope_type = django_filters.CharFilter(field_name="scope_type")

    class Meta:
        model = Membership
        fields: list[str] = []


def _get_role(role_id) -> AccessRole:
    try:
        return selectors.list_roles().get(id=role_id)
    except AccessRole.DoesNotExist:
        raise DomainError("Rôle introuvable.", code="role.not_found") from None


class PermissionCatalogView(ListAPIView):
    serializer_class = PermissionSerializer
    required_permission = permissions.ROLES_READ
    pagination_class = None
    queryset = Permission.objects.order_by("code")


class RoleListCreateView(APIView):
    required_permission = {"GET": permissions.ROLES_READ, "POST": permissions.ROLES_MANAGE}

    @extend_schema(responses=RoleSerializer(many=True))
    def get(self, request):
        return Response(RoleSerializer(selectors.list_roles(), many=True).data)

    @extend_schema(request=RoleWriteSerializer, responses={201: RoleSerializer})
    def post(self, request):
        data = RoleWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        if "name" not in data.validated_data:
            raise DomainError("Le nom est requis.", code="validation.error")
        role = access_services.create_role(
            actor=request.user,
            name=data.validated_data["name"],
            permission_codes=data.validated_data.get("permissions", []),
        )
        return Response(RoleSerializer(selectors.list_roles().get(id=role.id)).data, status=status.HTTP_201_CREATED)


class RoleDetailView(APIView):
    required_permission = {
        "GET": permissions.ROLES_READ,
        "PATCH": permissions.ROLES_MANAGE,
        "DELETE": permissions.ROLES_MANAGE,
    }

    def _role(self, pk) -> AccessRole:
        try:
            return selectors.list_roles().get(id=pk)
        except AccessRole.DoesNotExist:
            raise Http404 from None

    @extend_schema(responses=RoleSerializer)
    def get(self, request, pk):
        return Response(RoleSerializer(self._role(pk)).data)

    @extend_schema(request=RoleWriteSerializer, responses=RoleSerializer)
    def patch(self, request, pk):
        data = RoleWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        role = access_services.update_role(
            actor=request.user,
            role=self._role(pk),
            name=data.validated_data.get("name"),
            permission_codes=data.validated_data.get("permissions"),
        )
        return Response(RoleSerializer(self._role(role.id)).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        access_services.delete_role(actor=request.user, role=self._role(pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


class MembershipListCreateView(APIView):
    required_permission = {"GET": permissions.MEMBERSHIPS_READ, "POST": permissions.MEMBERSHIPS_MANAGE}
    filterset_class = MembershipFilter
    ordering_fields = ["id", "status"]

    @extend_schema(responses=MembershipSerializer(many=True))
    def get(self, request):
        from rest_framework.filters import OrderingFilter

        qs = selectors.list_memberships()
        qs = MembershipFilter(request.query_params, queryset=qs).qs
        qs = OrderingFilter().filter_queryset(request, qs, self)
        from apps.core.pagination import StandardPagination

        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(MembershipSerializer(page, many=True).data)

    @extend_schema(request=InviteSerializer, responses={201: MembershipSerializer})
    def post(self, request):
        data = InviteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        membership = access_services.invite_member(
            actor=request.user,
            email=data.validated_data["email"],
            role=_get_role(data.validated_data["role_id"]),
            scope_type=data.validated_data["scope_type"],
        )
        return Response(MembershipSerializer(membership).data, status=status.HTTP_201_CREATED)


class MembershipDetailView(APIView):
    required_permission = permissions.MEMBERSHIPS_MANAGE

    @extend_schema(request=MembershipUpdateSerializer, responses=MembershipSerializer)
    def patch(self, request, pk):
        try:
            membership = selectors.list_memberships().get(id=pk)
        except Membership.DoesNotExist:
            raise Http404 from None
        data = MembershipUpdateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        role = _get_role(data.validated_data["role_id"]) if "role_id" in data.validated_data else None
        membership = access_services.update_membership(
            actor=request.user, membership=membership,
            status=data.validated_data.get("status"), role=role,
        )
        return Response(MembershipSerializer(membership).data)
