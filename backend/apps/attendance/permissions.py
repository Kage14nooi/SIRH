"""Permissions du pointage. Données personnelles de tous les salariés : lecture et gestion sont SENSIBLES (2FA exigée
quand la politique est active). Décider d'une correction est distinct de la demander (quatre yeux)."""
DEVICE_READ = "attendance.device.read"
DEVICE_MANAGE = "attendance.device.manage"
EVENT_READ = "attendance.event.read"
PRESENCE_READ = "attendance.presence.read"
ANOMALY_READ = "attendance.anomaly.read"
ANOMALY_RESOLVE = "attendance.anomaly.resolve"
CORRECTION_REQUEST = "attendance.correction.request"
CORRECTION_APPROVE = "attendance.correction.approve"
POLICY_MANAGE = "attendance.policy.manage"
CONSENT_MANAGE = "attendance.consent.manage"

CATALOG = [
    (DEVICE_READ, "Consulter les pointeuses et les connecteurs"),
    (DEVICE_MANAGE, "Enregistrer et gérer les pointeuses"),
    (EVENT_READ, "Consulter les pointages"),
    (PRESENCE_READ, "Consulter les présences calculées"),
    (ANOMALY_READ, "Consulter les anomalies de pointage"),
    (ANOMALY_RESOLVE, "Traiter les anomalies de pointage"),
    (CORRECTION_REQUEST, "Demander une correction de pointage"),
    (CORRECTION_APPROVE, "Approuver ou rejeter une correction de pointage"),
    (POLICY_MANAGE, "Gérer la politique de pointage et de confidentialité"),
    (CONSENT_MANAGE, "Enregistrer et retirer les consentements biométriques"),
]
SENSITIVE = (DEVICE_MANAGE, EVENT_READ, PRESENCE_READ, CORRECTION_APPROVE, POLICY_MANAGE, CONSENT_MANAGE)
