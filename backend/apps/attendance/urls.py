from django.urls import path

from . import views

urlpatterns = [
    # Équipements -> SIRH (authentification par signature de l'équipement, pas de session)
    path("attendance/ingest/", views.DeviceIngestView.as_view()),
    # Administration
    path("attendance/connectors/", views.ConnectorListView.as_view()),
    path("attendance/devices/", views.DeviceListCreateView.as_view()),
    path("attendance/devices/<uuid:public_id>/", views.DeviceDetailView.as_view()),
    path("attendance/devices/<uuid:public_id>/activate/", views.DeviceActivateView.as_view()),
    path("attendance/devices/<uuid:public_id>/disable/", views.DeviceDisableView.as_view()),
    path("attendance/devices/<uuid:public_id>/retire/", views.DeviceRetireView.as_view()),
    path("attendance/devices/<uuid:public_id>/rotate-secret/", views.DeviceRotateSecretView.as_view()),
    path("attendance/devices/<uuid:public_id>/sync/", views.DeviceSyncView.as_view()),
    path("attendance/devices/<uuid:public_id>/mappings/", views.DeviceMappingListCreateView.as_view()),
    path("attendance/devices/<uuid:public_id>/mappings/<int:mapping_id>/", views.DeviceMappingDeleteView.as_view()),
    # Données
    path("attendance/events/", views.EventListView.as_view()),
    path("attendance/presence/", views.PresenceListView.as_view()),
    path("attendance/anomalies/", views.AnomalyListView.as_view()),
    path("attendance/anomalies/<uuid:public_id>/resolve/", views.AnomalyResolveView.as_view()),
    path("attendance/corrections/", views.CorrectionListCreateView.as_view()),
    path("attendance/corrections/<uuid:public_id>/approve/", views.CorrectionApproveView.as_view()),
    path("attendance/corrections/<uuid:public_id>/reject/", views.CorrectionRejectView.as_view()),
    # Confidentialité
    path("attendance/policies/<uuid:establishment_id>/", views.PolicyView.as_view()),
    path("attendance/consents/", views.ConsentListCreateView.as_view()),
    path("attendance/consents/<int:consent_id>/withdraw/", views.ConsentWithdrawView.as_view()),
]
