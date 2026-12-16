from django.urls import path

from . import views

urlpatterns = [
    path("workflows/definitions/", views.DefinitionListCreateView.as_view()),
    path("workflows/definitions/<uuid:public_id>/", views.DefinitionDetailView.as_view()),
    path("workflows/instances/", views.InstanceListView.as_view()),
    path("workflows/instances/<uuid:public_id>/cancel/", views.InstanceCancelView.as_view()),
    path("workflows/tasks/", views.MyTaskListView.as_view()),
    path("workflows/delegations/", views.DelegationListCreateView.as_view()),
    path("workflows/delegations/<uuid:public_id>/revoke/", views.DelegationRevokeView.as_view()),
    path("workflows/tasks/<uuid:public_id>/approve/", views.ApproveView.as_view()),
    path("workflows/tasks/<uuid:public_id>/reject/", views.RejectView.as_view()),
]
