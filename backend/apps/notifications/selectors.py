from .models import Notification


def inbox(user, *, unread_only=False):
    qs = Notification.objects.filter(user=user)  # le manager filtre déjà sur l'entreprise courante
    return (qs.filter(read_at__isnull=True) if unread_only else qs).order_by("-id")


def unread_count(user) -> int:
    return inbox(user, unread_only=True).count()


def get_own(user, public_id) -> Notification:
    return Notification.objects.get(user=user, public_id=public_id)
