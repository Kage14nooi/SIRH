from django.urls import path

from . import views

urlpatterns = [
    path("company/", views.CurrentCompanyView.as_view()),
    path("establishments/", views.EstablishmentListCreateView.as_view()),
    path("establishments/<uuid:public_id>/", views.EstablishmentDetailView.as_view()),
]
