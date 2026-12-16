from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import permission_service
from apps.core.tenant_context import require_tenant_id

from . import permissions, selectors, services
from .models import WorkflowDefinition, WorkflowDelegation, WorkflowInstance, WorkflowTask
from .serializers import (
    DefinitionSerializer, DefinitionWriteSerializer, DelegationCreateSerializer, DelegationSerializer, InstanceSerializer, TaskDecisionSerializer,
    TaskSerializer,
)


class DefinitionListCreateView(ListAPIView):
    serializer_class = DefinitionSerializer
    required_permission = {"GET": permissions.DEFINITION_READ, "POST": permissions.DEFINITION_MANAGE}

    def get_queryset(self):
        return selectors.definitions().prefetch_related("steps")

    @extend_schema(request=DefinitionWriteSerializer, responses={201: DefinitionSerializer})
    def post(self, request):
        data = DefinitionWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        steps = [{**s, "approver_user": str(s["approver_user"]) if "approver_user" in s else None} for s in data.validated_data["steps"]]
        definition = services.create_definition(actor=request.user, code=data.validated_data["code"],
                                                label=data.validated_data["label"], steps=steps)
        return Response(DefinitionSerializer(selectors.get_definition(definition.public_id)).data, status=201)


class DefinitionDetailView(APIView):
    required_permission = permissions.DEFINITION_READ

    @extend_schema(responses=DefinitionSerializer)
    def get(self, request, public_id):
        try:
            return Response(DefinitionSerializer(selectors.get_definition(public_id)).data)
        except WorkflowDefinition.DoesNotExist:
            raise NotFound()


class InstanceListView(ListAPIView):
    """Toutes les demandes (droit `instance.read`) ou seulement les siennes et celles à traiter."""

    serializer_class = InstanceSerializer
    required_permission = permissions.TASK_ACT

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return WorkflowInstance.unscoped.none()
        all_access = permission_service.has_permission(self.request.user, require_tenant_id(), permissions.INSTANCE_READ)
        return selectors.instances(self.request.user, all_access=all_access)


class InstanceCancelView(APIView):
    required_permission = permissions.TASK_ACT

    @extend_schema(request=None, responses=InstanceSerializer)
    def post(self, request, public_id):
        try:
            instance = WorkflowInstance.objects.get(public_id=public_id, requester=request.user)
        except WorkflowInstance.DoesNotExist:
            raise NotFound()
        return Response(InstanceSerializer(services.cancel(instance, actor=request.user)).data)


class MyTaskListView(ListAPIView):
    """Mes tâches, plus celles de mes délégants pendant la période de délégation."""

    serializer_class = TaskSerializer
    required_permission = permissions.TASK_ACT

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return WorkflowTask.unscoped.none()
        self.reach = selectors.Reach(self.request.user)
        return selectors.my_tasks(self.request.user, status=self.request.query_params.get("status", "pending") or None, reach=self.reach)

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "reach": getattr(self, "reach", None)}


class _Decide(APIView):
    required_permission = permissions.TASK_ACT
    approve = True

    @extend_schema(request=TaskDecisionSerializer, responses=InstanceSerializer)
    def post(self, request, public_id):
        try:
            task = selectors.get_my_task(request.user, public_id)  # hors affectation = 404
        except WorkflowTask.DoesNotExist:
            raise NotFound()
        data = TaskDecisionSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        instance = services.decide(task, actor=request.user, approve=self.approve, comment=data.validated_data["comment"])
        return Response(InstanceSerializer(instance).data)


class ApproveView(_Decide):
    approve = True


class RejectView(_Decide):
    approve = False


class DelegationListCreateView(ListAPIView):
    """Mes délégations : données (`direction=given`) et reçues (`received`). Création : toujours pour MOI."""

    serializer_class = DelegationSerializer
    required_permission = permissions.TASK_ACT

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return WorkflowDelegation.unscoped.none()
        return selectors.my_delegations(self.request.user)

    @extend_schema(request=DelegationCreateSerializer, responses={201: DelegationSerializer})
    def post(self, request):
        data = DelegationCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        delegation = services.create_delegation(actor=request.user, valid_from=v["valid_from"], valid_to=v["valid_to"],
                                                delegate_email=v.get("delegate_email"), delegate_public_id=v.get("delegate"))
        return Response(DelegationSerializer(selectors.get_given_delegation(request.user, delegation.public_id),
                                             context={"request": request}).data, status=201)


class DelegationRevokeView(APIView):
    required_permission = permissions.TASK_ACT

    @extend_schema(request=None, responses=DelegationSerializer)
    def post(self, request, public_id):
        try:
            delegation = selectors.get_given_delegation(request.user, public_id)  # celle d'un autre = 404
        except WorkflowDelegation.DoesNotExist:
            raise NotFound()
        services.revoke_delegation(delegation, actor=request.user)
        return Response(DelegationSerializer(selectors.get_given_delegation(request.user, public_id), context={"request": request}).data)
