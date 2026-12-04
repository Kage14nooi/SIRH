from django.urls import path

from . import views

urlpatterns = [
    path("payroll/periods/", views.PeriodListCreateView.as_view()),
    path("payroll/runs/", views.RunListCreateView.as_view()),
    path("payroll/runs/<uuid:public_id>/", views.RunDetailView.as_view()),
    path("payroll/runs/<uuid:public_id>/inputs/", views.RunInputsView.as_view()),
    path("payroll/runs/<uuid:public_id>/calculate/", views.RunCalculateView.as_view()),
    path("payroll/runs/<uuid:public_id>/submit/", views.RunSubmitView.as_view()),
    path("payroll/runs/<uuid:public_id>/approve/", views.RunApproveView.as_view()),
    path("payroll/runs/<uuid:public_id>/reject/", views.RunRejectView.as_view()),
    path("payroll/runs/<uuid:public_id>/pay/", views.RunPayView.as_view()),
    path("payroll/runs/<uuid:public_id>/close/", views.RunCloseView.as_view()),
    path("payroll/runs/<uuid:public_id>/payslips/", views.RunPayslipsView.as_view()),
    path("payroll/runs/<uuid:public_id>/employees/<int:employee_ref>/calculations/", views.CalculationHistoryView.as_view()),
    path("payroll/payslips/<uuid:public_id>/", views.PayslipDetailView.as_view()),
    path("payroll/regularizations/", views.RegularizationCreateView.as_view()),
    path("payroll/rule-sets/", views.RuleSetListView.as_view()),
]
