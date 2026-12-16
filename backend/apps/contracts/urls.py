from django.urls import path

from . import views

urlpatterns = [
    path("contract-types/", views.ContractTypeListCreateView.as_view()),
    path("contract-types/<uuid:public_id>/", views.ContractTypeDetailView.as_view()),
    path("contract-types/<uuid:public_id>/rules/", views.TypeRulesView.as_view()),
    path("contracts/", views.ContractListCreateView.as_view()),
    path("contracts/<uuid:public_id>/", views.ContractDetailView.as_view()),
    path("contracts/<uuid:public_id>/activate/", views.ActivateView.as_view()),
    path("contracts/<uuid:public_id>/suspend/", views.SuspendView.as_view()),
    path("contracts/<uuid:public_id>/resume/", views.ResumeView.as_view()),
    path("contracts/<uuid:public_id>/terminate/", views.TerminateView.as_view()),
    path("contracts/<uuid:public_id>/extend/", views.ExtendView.as_view()),
    path("contracts/<uuid:public_id>/cancel/", views.CancelView.as_view()),
    path("contracts/<uuid:public_id>/amendments/", views.AmendmentsView.as_view()),
    path("contracts/<uuid:public_id>/salaries/", views.SalaryView.as_view()),
]
