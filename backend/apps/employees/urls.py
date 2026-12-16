from django.urls import path

from . import views

urlpatterns = [
    path("employees/", views.EmployeeListCreateView.as_view()),
    path("employees/<uuid:public_id>/", views.EmployeeDetailView.as_view()),
    path("employees/<uuid:public_id>/hire/", views.HireView.as_view()),
    path("employees/<uuid:public_id>/activate/", views.ActivateView.as_view()),
    path("employees/<uuid:public_id>/suspend/", views.SuspendView.as_view()),
    path("employees/<uuid:public_id>/exit/", views.ExitView.as_view()),
    path("employees/<uuid:public_id>/link-user/", views.LinkUserView.as_view()),
    path("employees/<uuid:public_id>/assignments/", views.AssignmentListCreateView.as_view()),
    path("employees/<uuid:public_id>/sensitive/", views.SensitiveView.as_view()),
]
