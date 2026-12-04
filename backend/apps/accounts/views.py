import time

from django.contrib.auth import login, logout
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from django.conf import settings

from apps.core.exceptions import InvalidCredentials
from apps.core.tenant_context import get_current_tenant_id
from apps.tenants.serializers import CompanySerializer

from . import selectors, services, tokens, two_factor
from .models import User
from .serializers import (
    CodeSerializer,
    DisableTwoFactorSerializer,
    LoginSerializer,
    PasswordResetRequestSerializer,
    TokenPasswordSerializer,
)

BACKEND = "django.contrib.auth.backends.ModelBackend"
PENDING_KEY = "pending_2fa"

MeResponse = inline_serializer(
    "Me",
    {
        "id": serializers.UUIDField(),
        "email": serializers.EmailField(),
        "first_name": serializers.CharField(),
        "last_name": serializers.CharField(),
        "two_factor_enabled": serializers.BooleanField(),
        "companies": CompanySerializer(many=True),
        "permissions": serializers.ListField(child=serializers.CharField()),
    },
)
Ack = inline_serializer("Ack", {"ok": serializers.BooleanField()})


@method_decorator(csrf_protect, name="dispatch")
class PublicPostView(APIView):
    """Endpoint public en POST : pas de session requise mais CSRF imposé (anti login-CSRF)."""

    permission_classes = [AllowAny]
    authentication_classes = []


class CsrfView(APIView):
    """Pose le cookie CSRF (à appeler avant tout POST public)."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(responses=inline_serializer("Csrf", {"csrf_token": serializers.CharField()}))
    def get(self, request):
        return Response({"csrf_token": get_token(request)})


class LoginView(PublicPostView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    @extend_schema(
        request=LoginSerializer,
        responses={
            200: inline_serializer("LoginResult", {"id": serializers.UUIDField(), "email": serializers.EmailField()}),
            202: inline_serializer("TwoFactorRequired", {"two_factor_required": serializers.BooleanField()}),
            401: OpenApiResponse(description="auth.invalid_credentials"),
            403: OpenApiResponse(description="auth.account_locked"),
        },
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.verify_password(**serializer.validated_data)
        if user.totp_enabled:
            request._request.session[PENDING_KEY] = {"uid": user.id, "ts": time.time()}
            return Response({"two_factor_required": True}, status=status.HTTP_202_ACCEPTED)
        services.complete_login(user)
        login(request._request, user, backend=BACKEND)
        return Response({"id": str(user.public_id), "email": user.email})


class TwoFactorVerifyView(PublicPostView):
    """Deuxième étape du login : code TOTP ou code de secours."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    @extend_schema(request=CodeSerializer, responses={200: Ack, 401: OpenApiResponse(description="auth.2fa_invalid")})
    def post(self, request):
        data = CodeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        pending = request._request.session.get(PENDING_KEY)
        if not pending or time.time() - pending["ts"] > settings.TWO_FACTOR_CHALLENGE_SECONDS:
            request._request.session.pop(PENDING_KEY, None)
            raise InvalidCredentials()
        user = User.objects.filter(id=pending["uid"], status="active").first()
        if user is None:
            raise InvalidCredentials()
        two_factor.verify_second_factor(user, data.validated_data["code"])
        services.complete_login(user)
        login(request._request, user, backend=BACKEND)  # change la clé de session
        return Response({"ok": True})


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        logout(request._request)
        return Response(status=204)


class MeView(APIView):
    """Utilisateur courant, ses entreprises, et ses permissions effectives pour l'entreprise active
    (affichage seulement : le backend revérifie chaque action)."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses=MeResponse)
    def get(self, request):
        company_id = get_current_tenant_id()
        permissions = (
            sorted(selectors.effective_permission_codes(request.user, company_id)) if company_id else []
        )
        return Response(
            {
                "id": str(request.user.public_id),
                "email": request.user.email,
                "first_name": request.user.first_name,
                "last_name": request.user.last_name,
                "two_factor_enabled": request.user.totp_enabled,
                "companies": CompanySerializer(selectors.list_user_companies(request.user), many=True).data,
                "permissions": permissions,
            }
        )


class TwoFactorSetupView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        request=None,
        responses=inline_serializer(
            "TwoFactorSetup", {"secret": serializers.CharField(), "otpauth_uri": serializers.CharField()}
        ),
    )
    def post(self, request):
        secret, uri = two_factor.begin_setup(request.user)
        return Response({"secret": secret, "otpauth_uri": uri})


class TwoFactorConfirmView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        request=CodeSerializer,
        responses=inline_serializer("RecoveryCodes", {"recovery_codes": serializers.ListField(child=serializers.CharField())}),
    )
    def post(self, request):
        data = CodeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return Response({"recovery_codes": two_factor.confirm_setup(request.user, data.validated_data["code"])})


class TwoFactorDisableView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=DisableTwoFactorSerializer, responses={200: Ack})
    def post(self, request):
        data = DisableTwoFactorSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        two_factor.disable(request.user, **data.validated_data)
        return Response({"ok": True})


class ActivateAccountView(PublicPostView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "token"

    @extend_schema(request=TokenPasswordSerializer, responses={200: Ack})
    def post(self, request):
        data = TokenPasswordSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        tokens.activate_account(data.validated_data["token"], data.validated_data["password"])
        return Response({"ok": True})


class PasswordResetRequestView(PublicPostView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password_reset"

    @extend_schema(request=PasswordResetRequestSerializer, responses={202: Ack})
    def post(self, request):
        data = PasswordResetRequestSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        tokens.request_password_reset(data.validated_data["email"])
        return Response({"ok": True}, status=status.HTTP_202_ACCEPTED)  # identique que le compte existe ou non


class PasswordResetConfirmView(PublicPostView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "token"

    @extend_schema(request=TokenPasswordSerializer, responses={200: Ack})
    def post(self, request):
        data = TokenPasswordSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        tokens.confirm_password_reset(data.validated_data["token"], data.validated_data["password"])
        return Response({"ok": True})
