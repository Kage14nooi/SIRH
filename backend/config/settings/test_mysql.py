"""Tests contre un vrai MySQL (CI / vérification manuelle) : mêmes réglages de test, mais la base réelle.
Prérequis : un utilisateur pouvant créer la base de test (ex. root sur un MySQL jetable)."""
from .test import *  # noqa: F401,F403  (pose aussi les variables d'environnement de test)
from .base import DATABASES as _MYSQL  # noqa: E402

DATABASES = _MYSQL
