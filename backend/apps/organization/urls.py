from django.urls import path

from . import views

urlpatterns = [
    path("departments/", views.DepartmentListCreateView.as_view()),
    path("departments/<uuid:public_id>/", views.DepartmentDetailView.as_view()),
    path("positions/", views.PositionListCreateView.as_view()),
    path("positions/<uuid:public_id>/", views.PositionDetailView.as_view()),
]
