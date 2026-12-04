import time

from django.contrib.auth import login, logout
from django.http import Http404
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

from apps.core import permission_registry
from apps.core.exceptions import InvalidCredentials
from apps.core.tenant_context import get_current_tenant_id
from apps.tenants.serializers import CompanySerializer

from . import passwords, selectors, services, session_policy, tokens, two_factor
from .models import User, UserSession
from .serializers import (
    CodeSerializer,
    DisableTwoFactorSerializer,
    LoginSerializer,
    PasswordChangeSerializer,
    PasswordResetRequestSerializer,
    SessionSerializer,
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
        "two_factor_required": serializers.BooleanField(),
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
        session_policy.register_session(request._request, user)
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
        session_policy.register_session(request._request, user)
        return Response({"ok": True})


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        session_policy.forget_current(request._request)
        logout(request._request)
        return Response(status=204)


class MeView(APIView):
    """Utilisateur courant, ses entreprises, et ses permissions effectives pour l'entreprise active
    (affichage seulement : le backend revérifie chaque action)."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses=MeResponse)
    def get(self, request):
        company_id = get_current_tenant_id()
        codes = selectors.effective_permission_codes(request.user, company_id) if company_id else frozenset()
        permissions = sorted(codes)
        # La 2FA est EXIGÉE (et pas encore activée) : l'interface doit y inviter l'utilisateur. Calcul serveur.
        two_factor_required = bool(
            settings.ENFORCE_2FA_FOR_SENSITIVE and not request.user.totp_enabled
            and codes & permission_registry.sensitive_codes()
        )
        return Response(
            {
                "id": str(request.user.public_id),
                "email": request.user.email,
                "first_name": request.user.first_name,
                "last_name": request.user.last_name,
                "two_factor_enabled": request.user.totp_enabled,
                "two_factor_required": two_factor_required,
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


class PasswordChangeView(APIView):
    """Changement de mot de passe de l'utilisateur connecté (mot de passe actuel exigé)."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "token"

    @extend_schema(
        request=PasswordChangeSerializer,
        responses=inline_serializer("PasswordChanged", {"ok": serializers.BooleanField(), "revoked_sessions": serializers.IntegerField()}),
    )
    def post(self, request):
        data = PasswordChangeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        revoked = passwords.change_password(
            request._request, request.user,
            current_password=data.validated_data["current_password"], new_password=data.validated_data["new_password"],
        )
        return Response({"ok": True, "revoked_sessions": revoked})


class SessionListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=SessionSerializer(many=True))
    def get(self, request):
        current = session_policy.current_hash(request._request)
        rows = [{"public_id": s.public_id, "ip_address": s.ip_address, "user_agent": s.user_agent,
                 "created_at": s.created_at, "last_seen_at": s.last_seen_at, "current": s.session_hash == current}
                for s in session_policy.list_active(request.user)]
        return Response(SessionSerializer(rows, many=True).data)


class SessionRevokeView(APIView):
    """Révoque UNE session de l'utilisateur (jamais celle d'un autre : filtrée par utilisateur → 404)."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={204: None})
    def delete(self, request, public_id):
        session = UserSession.objects.filter(user=request.user, public_id=public_id).first()
        if session is None:
            raise Http404
        session_policy.revoke(session)
        return Response(status=204)


class SessionRevokeOthersView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses=inline_serializer("Revoked", {"revoked_sessions": serializers.IntegerField()}))
    def post(self, request):
        return Response({"revoked_sessions": session_policy.revoke_all(
            request.user, except_hash=session_policy.current_hash(request._request))})
