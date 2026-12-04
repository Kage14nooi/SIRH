"""Lectures du pointage, toujours scopées par le tenant courant (TenantManager)."""
from .models import (
    AttendanceAnomaly, AttendanceCorrection, AttendanceEvent, BiometricConsent, DailyAttendance, Device, DeviceUserMapping,
)


def list_devices():
    return Device.objects.select_related("establishment").order_by("name")


def get_device(public_id) -> Device:
    return list_devices().get(public_id=public_id)


def list_mappings(device):
    return DeviceUserMapping.objects.filter(device=device).order_by("terminal_user_id")


def list_events():
    return AttendanceEvent.objects.select_related("device", "establishment").order_by("-occurred_at", "-id")


def list_presence():
    return DailyAttendance.objects.order_by("-work_date", "employee_ref")


def list_anomalies():
    return AttendanceAnomaly.objects.select_related("device").order_by("-created_at", "-id")


def list_corrections():
    return AttendanceCorrection.objects.select_related("establishment").order_by("-created_at", "-id")


def list_consents():
    return BiometricConsent.objects.order_by("-granted_at", "-id")
