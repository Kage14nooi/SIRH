import time

from django.conf import settings
from django.contrib.auth import logout

LOGIN_AT_KEY = "login_at"


class AbsoluteSessionMiddleware:
    """Durée de vie ABSOLUE de la session (en plus de l'expiration glissante).

    SESSION_SAVE_EVERY_REQUEST prolonge la session à chaque requête : sans plafond, une session
    volée active resterait valable indéfiniment. Passé SESSION_ABSOLUTE_SECONDS depuis la
    connexion, la session est détruite quoi qu'il arrive."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            started = request.session.get(LOGIN_AT_KEY)
            if started is None:
                request.session[LOGIN_AT_KEY] = time.time()
            elif time.time() - started > settings.SESSION_ABSOLUTE_SECONDS:
                logout(request)
        return self.get_response(request)
