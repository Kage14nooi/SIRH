"""API du pointage. Vues fines : authentifier, autoriser (permission déclarée), appeler un service/selector.

`DeviceIngestView` est le SEUL endpoint non lié à une session : il s'authentifie par la signature de l'équipement, et le
tenant est déduit de l'équipement (jamais d'un en-tête fourni par l'appelant)."""
import json

from django.http import Http404
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.generics import ListAPIView, ListCreateAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core.exceptions import DomainError
from apps.core.request_context import get_request_info
from apps.core.tenant_context import tenant_context
from apps.tenants.models import Establishment

from . import anomalies, corrections, device_auth, device_services, ingestion, privacy, selectors, sync
from . import permissions as perms
from .filters import AnomalyFilter, CorrectionFilter, EventFilter, PresenceFilter
from .models import AttendanceAnomaly, AttendanceCorrection, AttendanceEvent, BiometricConsent, Device, DeviceUserMapping
from .serializers import (
    AnomalyResolveSerializer, AnomalySerializer, ConnectorSerializer, ConsentCreateSerializer, ConsentSerializer,
    CorrectionCreateSerializer, CorrectionSerializer, DecisionSerializer, DeviceCreateSerializer, DeviceSerializer,
    DeviceUpdateSerializer, DeviceWithSecretSerializer, EventSerializer, MappingCreateSerializer, MappingSerializer,
    PolicySerializer, PresenceSerializer, connector_rows,
)

DEVICE_HEADERS = [OpenApiParameter(n, str, OpenApiParameter.HEADER, required=True) for n in ("X-Device-Id", "X-Timestamp", "X-Nonce", "X-Signature")]
IngestResponse = inline_serializer("IngestResult", {
    "received": serializers.IntegerField(), "accepted": serializers.IntegerField(), "duplicates": serializers.IntegerField(),
    "rejected": serializers.IntegerField(), "server_time": serializers.DateTimeField(),
})


def _device(public_id) -> Device:
    try:
        return selectors.get_device(public_id)
    except Device.DoesNotExist:
        raise Http404 from None


def _establishment(public_id) -> Establishment:
    try:
        return Establishment.objects.get(public_id=public_id)
    except Establishment.DoesNotExist:
        raise DomainError("Établissement introuvable.", code="attendance.establishment_not_found") from None


def _body(request_id, code, message, http_status, details=None):
    return Response({"code": code, "message": message, "details": details, "request_id": request_id}, status=http_status)


# ------------------------------------------------------------------------------------------------ Ingestion (équipement)

class DeviceIngestView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]  # authentification par signature d'équipement, pas par session
    parser_classes = []              # le corps est lu BRUT : c'est lui qui est signé
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "device_ingest"

    @extend_schema(parameters=DEVICE_HEADERS, request={"application/json": {"type": "object"}}, responses={200: IngestResponse})
    def post(self, request):
        from django.utils import timezone

        rid = get_request_info().request_id
        body = request._request.body
        try:
            device = device_auth.authenticate(
                device_id=request.headers.get("X-Device-Id", ""), timestamp=request.headers.get("X-Timestamp", ""),
                nonce=request.headers.get("X-Nonce", ""), signature=request.headers.get("X-Signature", ""), body=body,
            )
        except device_auth.DeviceAuthFailed:  # réponse UNIQUE : rien n'indique ce qui a échoué
            return _body(rid, "attendance.device_auth_failed", "Authentification refusée.", status.HTTP_401_UNAUTHORIZED)
        except device_auth.DeviceRateLimited:
            return _body(rid, "attendance.device_rate_limited", "Trop de requêtes.", status.HTTP_429_TOO_MANY_REQUESTS)
        try:
            payload = json.loads(body)
        except ValueError:
            return _body(rid, "attendance.payload_invalid", "Corps JSON invalide.", status.HTTP_400_BAD_REQUEST)
        with tenant_context(device.company_id):
            try:
                result = ingestion.process_payload(device, payload)
            except ingestion.BiometricPayloadRejected as exc:
                return _body(rid, "attendance.biometric_payload_rejected",
                             "Charge utile refusée : le SIRH n'accepte aucune donnée biométrique (identifiants et événements seulement).",
                             status.HTTP_422_UNPROCESSABLE_ENTITY, {"fields": exc.fields})
        return Response({"received": result.received, "accepted": result.accepted, "duplicates": result.duplicates,
                         "rejected": result.rejected, "server_time": timezone.now()})


# ------------------------------------------------------------------------------------------------ Équipements

class ConnectorListView(APIView):
    required_permission = perms.DEVICE_READ

    @extend_schema(responses=ConnectorSerializer(many=True))
    def get(self, request):
        return Response(ConnectorSerializer(connector_rows(), many=True).data)


class DeviceListCreateView(ListCreateAPIView):
    serializer_class = DeviceSerializer
    required_permission = {"GET": perms.DEVICE_READ, "POST": perms.DEVICE_MANAGE}
    ordering_fields = ["name", "created_at", "last_seen_at"]

    def get_queryset(self):
        return selectors.list_devices()

    @extend_schema(request=DeviceCreateSerializer, responses={201: DeviceWithSecretSerializer})
    def post(self, request, *args, **kwargs):
        data = DeviceCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        device, secret = device_services.register_device(
            actor=request.user, establishment=_establishment(v["establishment"]), name=v["name"], vendor=v["vendor"],
            model=v["model"], serial_number=v["serial_number"], transport=v["transport"], timezone_name=v["timezone"],
            config=v["config"], pull_credential=v.get("pull_credential"),
        )
        body = DeviceSerializer(selectors.get_device(device.public_id)).data
        return Response({**body, "secret": secret}, status=status.HTTP_201_CREATED)  # SEULE fois où le secret est montré


class DeviceDetailView(APIView):
    required_permission = {"GET": perms.DEVICE_READ, "PATCH": perms.DEVICE_MANAGE}

    @extend_schema(responses=DeviceSerializer)
    def get(self, request, public_id):
        return Response(DeviceSerializer(_device(public_id)).data)

    @extend_schema(request=DeviceUpdateSerializer, responses=DeviceSerializer)
    def patch(self, request, public_id):
        data = DeviceUpdateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        fields = dict(data.validated_data)
        if "timezone" in fields:
            fields["timezone_name"] = fields.pop("timezone")
        device = device_services.update_device(actor=request.user, device=_device(public_id), **fields)
        return Response(DeviceSerializer(device).data)


class _DeviceAction(APIView):
    required_permission = perms.DEVICE_MANAGE


class DeviceStatusView(_DeviceAction):
    """activate | disable | retire."""

    target = ""

    @extend_schema(request=None, responses=DeviceSerializer)
    def post(self, request, public_id):
        return Response(DeviceSerializer(device_services.set_status(actor=request.user, device=_device(public_id), status=self.target)).data)


class DeviceActivateView(DeviceStatusView):
    target = "active"


class DeviceDisableView(DeviceStatusView):
    target = "disabled"


class DeviceRetireView(DeviceStatusView):
    target = "retired"


class DeviceRotateSecretView(_DeviceAction):
    @extend_schema(request=None, responses=DeviceWithSecretSerializer)
    def post(self, request, public_id):
        device = _device(public_id)
        secret = device_services.rotate_secret(actor=request.user, device=device)
        device.refresh_from_db()
        return Response({**DeviceSerializer(device).data, "secret": secret})


class DeviceSyncView(_DeviceAction):
    @extend_schema(request=None, responses=inline_serializer("SyncResult", {"synced": serializers.BooleanField(), "last_error": serializers.CharField()}))
    def post(self, request, public_id):
        device = _device(public_id)
        if device.transport != "pull":
            raise DomainError("Ce terminal envoie lui-même ses pointages (push).", code="attendance.unsupported_transport")
        outcome = sync.sync_device(device)
        device.refresh_from_db()
        return Response({"synced": outcome is not None, "last_error": device.last_error})


class DeviceMappingListCreateView(APIView):
    required_permission = {"GET": perms.DEVICE_READ, "POST": perms.DEVICE_MANAGE}

    @extend_schema(responses=MappingSerializer(many=True))
    def get(self, request, public_id):
        return Response(MappingSerializer(selectors.list_mappings(_device(public_id)), many=True).data)

    @extend_schema(request=MappingCreateSerializer, responses={201: MappingSerializer})
    def post(self, request, public_id):
        data = MappingCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        mapping = device_services.map_user(actor=request.user, device=_device(public_id), **data.validated_data)
        return Response(MappingSerializer(mapping).data, status=status.HTTP_201_CREATED)


class DeviceMappingDeleteView(APIView):
    required_permission = perms.DEVICE_MANAGE

    @extend_schema(request=None, responses={204: None})
    def delete(self, request, public_id, mapping_id):
        device = _device(public_id)
        mapping = DeviceUserMapping.objects.filter(device=device, pk=mapping_id).first()
        if mapping is None:
            raise Http404
        device_services.unmap_user(actor=request.user, mapping=mapping)
        return Response(status=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------------------------------------ Lectures

class EventListView(ListAPIView):
    serializer_class = EventSerializer
    filterset_class = EventFilter
    required_permission = perms.EVENT_READ
    ordering_fields = ["occurred_at", "received_at"]

    def get_queryset(self):
        return selectors.list_events()


class PresenceListView(ListAPIView):
    serializer_class = PresenceSerializer
    filterset_class = PresenceFilter
    required_permission = perms.PRESENCE_READ
    ordering_fields = ["work_date", "employee_ref", "worked_seconds"]

    def get_queryset(self):
        return selectors.list_presence()


class AnomalyListView(ListAPIView):
    serializer_class = AnomalySerializer
    filterset_class = AnomalyFilter
    required_permission = perms.ANOMALY_READ
    ordering_fields = ["created_at", "severity", "kind"]

    def get_queryset(self):
        return selectors.list_anomalies()


class AnomalyResolveView(APIView):
    required_permission = perms.ANOMALY_RESOLVE

    @extend_schema(request=AnomalyResolveSerializer, responses=AnomalySerializer)
    def post(self, request, public_id):
        try:
            anomaly = AttendanceAnomaly.objects.get(public_id=public_id)
        except AttendanceAnomaly.DoesNotExist:
            raise Http404 from None
        data = AnomalyResolveSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(AnomalySerializer(anomalies.resolve(actor=request.user, anomaly=anomaly, **data.validated_data)).data)


# ------------------------------------------------------------------------------------------------ Corrections

class CorrectionListCreateView(ListCreateAPIView):
    serializer_class = CorrectionSerializer
    filterset_class = CorrectionFilter
    required_permission = {"GET": perms.EVENT_READ, "POST": perms.CORRECTION_REQUEST}

    def get_queryset(self):
        return selectors.list_corrections()

    @extend_schema(request=CorrectionCreateSerializer, responses={201: CorrectionSerializer})
    def post(self, request, *args, **kwargs):
        data = CorrectionCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        target = None
        if "target_event" in v:
            target = AttendanceEvent.objects.select_related("establishment").filter(pk=v["target_event"]).first()
            if target is None:
                raise Http404
        correction = corrections.request_correction(
            actor=request.user, kind=v["kind"], employee_ref=v.get("employee_ref"), reason=v["reason"],
            establishment=_establishment(v["establishment"]) if "establishment" in v else None,
            occurred_at=v.get("occurred_at"), direction=v.get("direction", ""), target_event=target,
        )
        return Response(CorrectionSerializer(selectors.list_corrections().get(pk=correction.pk)).data, status=status.HTTP_201_CREATED)


class _CorrectionDecision(APIView):
    required_permission = perms.CORRECTION_APPROVE
    approve = True

    @extend_schema(request=DecisionSerializer, responses=CorrectionSerializer)
    def post(self, request, public_id):
        try:
            correction = AttendanceCorrection.objects.get(public_id=public_id)
        except AttendanceCorrection.DoesNotExist:
            raise Http404 from None
        data = DecisionSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        done = corrections.decide(actor=request.user, correction=correction, approve=self.approve, note=data.validated_data["note"])
        return Response(CorrectionSerializer(selectors.list_corrections().get(pk=done.pk)).data)


class CorrectionApproveView(_CorrectionDecision):
    approve = True


class CorrectionRejectView(_CorrectionDecision):
    approve = False


# ------------------------------------------------------------------------------------------------ Politique et consentements

class PolicyView(APIView):
    required_permission = {"GET": perms.DEVICE_READ, "PUT": perms.POLICY_MANAGE}

    @extend_schema(responses=PolicySerializer)
    def get(self, request, establishment_id):
        return Response(PolicySerializer(privacy.get_policy(_establishment(establishment_id))).data)

    @extend_schema(request=PolicySerializer, responses=PolicySerializer)
    def put(self, request, establishment_id):
        data = PolicySerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        policy = privacy.update_policy(actor=request.user, establishment=_establishment(establishment_id), **data.validated_data)
        return Response(PolicySerializer(policy).data)


class ConsentListCreateView(ListCreateAPIView):
    serializer_class = ConsentSerializer
    required_permission = {"GET": perms.CONSENT_MANAGE, "POST": perms.CONSENT_MANAGE}

    def get_queryset(self):
        return selectors.list_consents()

    @extend_schema(request=ConsentCreateSerializer, responses={201: ConsentSerializer})
    def post(self, request, *args, **kwargs):
        data = ConsentCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        consent = privacy.record_consent(actor=request.user, **data.validated_data)
        return Response(ConsentSerializer(consent).data, status=status.HTTP_201_CREATED)


class ConsentWithdrawView(APIView):
    required_permission = perms.CONSENT_MANAGE

    @extend_schema(request=None, responses=ConsentSerializer)
    def post(self, request, consent_id):
        try:
            consent = BiometricConsent.objects.get(pk=consent_id)
        except BiometricConsent.DoesNotExist:
            raise Http404 from None
        return Response(ConsentSerializer(privacy.withdraw_consent(actor=request.user, consent=consent)).data)
