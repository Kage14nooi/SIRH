from django.http import JsonResponse
from django.urls import include, path


def health(_request):
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("health/", health),
    path("api/v1/", include("apps.accounts.urls")),
    path("api/v1/", include("apps.tenants.urls")),
    path("api/v1/", include("apps.audit.urls")),
    path("api/v1/", include("apps.payroll.urls")),
    path("api/v1/", include("apps.attendance.urls")),
    path("api/v1/organization/", include("apps.organization.urls")),
    path("api/v1/", include("apps.employees.urls")),
    path("api/v1/", include("apps.contracts.urls")),
    path("api/v1/", include("apps.workflows.urls")),
    path("api/v1/", include("apps.leaves.urls")),
    path("api/v1/", include("apps.notifications.urls")),
]
