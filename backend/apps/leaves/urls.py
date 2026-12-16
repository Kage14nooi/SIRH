from django.urls import path

from . import views

urlpatterns = [
    path("leave-types/", views.LeaveTypeListCreateView.as_view()),
    path("leave-types/<uuid:public_id>/", views.LeaveTypeDetailView.as_view()),
    path("leaves/requests/", views.RequestListCreateView.as_view()),
    path("leaves/requests/mine/", views.MyRequestListView.as_view()),
    path("leaves/requests/<uuid:public_id>/cancel/", views.RequestCancelView.as_view()),
    path("leaves/balances/", views.BalanceListView.as_view()),
    path("leaves/balances/mine/", views.MyBalanceListView.as_view()),
    path("leaves/balances/adjust/", views.BalanceAdjustView.as_view()),
]
