from django.conf import settings
from django.http import Http404
from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from . import access_views, views


class DocsGateMixin:
    """404 quand la documentation est désactivée (production) : pas de cartographie de l'API ni
    de script CDN servi sur l'origine authentifiée. Évalué à chaque requête (testable)."""

    def dispatch(self, request, *args, **kwargs):
        if not settings.ENABLE_API_DOCS:
            raise Http404
        return super().dispatch(request, *args, **kwargs)


class GatedSchemaView(DocsGateMixin, SpectacularAPIView):
    pass


class GatedSwaggerView(DocsGateMixin, SpectacularSwaggerView):
    pass


urlpatterns = [
    path("auth/csrf/", views.CsrfView.as_view()),
    path("auth/login/", views.LoginView.as_view()),
    path("auth/2fa/verify/", views.TwoFactorVerifyView.as_view()),
    path("auth/2fa/setup/", views.TwoFactorSetupView.as_view()),
    path("auth/2fa/confirm/", views.TwoFactorConfirmView.as_view()),
    path("auth/2fa/disable/", views.TwoFactorDisableView.as_view()),
    path("auth/logout/", views.LogoutView.as_view()),
    path("auth/activate/", views.ActivateAccountView.as_view()),
    path("auth/password-reset/", views.PasswordResetRequestView.as_view()),
    path("auth/password-reset/confirm/", views.PasswordResetConfirmView.as_view()),
    path("me/", views.MeView.as_view()),
    path("auth/password/change/", views.PasswordChangeView.as_view()),
    path("auth/sessions/", views.SessionListView.as_view()),
    path("auth/sessions/revoke-others/", views.SessionRevokeOthersView.as_view()),
    path("auth/sessions/<uuid:public_id>/", views.SessionRevokeView.as_view()),
    path("permissions/", access_views.PermissionCatalogView.as_view()),
    path("roles/", access_views.RoleListCreateView.as_view()),
    path("roles/<int:pk>/", access_views.RoleDetailView.as_view()),
    path("memberships/", access_views.MembershipListCreateView.as_view()),
    path("memberships/<int:pk>/", access_views.MembershipDetailView.as_view()),
    path("schema/", GatedSchemaView.as_view(), name="schema"),
    path("docs/", GatedSwaggerView.as_view(url_name="schema")),
]
