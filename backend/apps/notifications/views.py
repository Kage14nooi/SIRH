from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from . import permissions, selectors, services
from .models import Notification
from .serializers import NotificationSerializer, UnreadCountSerializer


class InboxView(ListAPIView):
    serializer_class = NotificationSerializer
    required_permission = permissions.INBOX_USE

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Notification.unscoped.none()
        return selectors.inbox(self.request.user, unread_only=self.request.query_params.get("unread") == "1")

    @extend_schema(parameters=[OpenApiParameter("unread", str, required=False)])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class UnreadCountView(APIView):
    required_permission = permissions.INBOX_USE

    @extend_schema(responses=UnreadCountSerializer)
    def get(self, request):
        return Response({"unread": selectors.unread_count(request.user)})


class MarkReadView(APIView):
    required_permission = permissions.INBOX_USE

    @extend_schema(request=None, responses=NotificationSerializer)
    def post(self, request, public_id):
        try:
            notification = selectors.get_own(request.user, public_id)  # celle d'un autre = 404
        except Notification.DoesNotExist:
            raise NotFound()
        return Response(NotificationSerializer(services.mark_read(notification)).data)


class MarkAllReadView(APIView):
    required_permission = permissions.INBOX_USE

    @extend_schema(request=None, responses=UnreadCountSerializer)
    def post(self, request):
        services.mark_all_read(request.user)
        return Response({"unread": 0})
