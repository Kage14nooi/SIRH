"""Garde SSRF pour l'interrogation (pull) des terminaux : le serveur ne contacte QUE des réseaux explicitement autorisés.

Sans cette garde, quiconque peut enregistrer un équipement ferait émettre au serveur des requêtes vers n'importe quelle
adresse (service de métadonnées du cloud, base interne, Redis…). Par défaut AUCUN réseau n'est autorisé : le pull est
désactivé tant que l'exploitation n'a pas listé les plages des pointeuses (ATTENDANCE_PULL_ALLOWED_CIDRS).

Limite connue : résolution DNS puis connexion = fenêtre de « DNS rebinding » ; exécuter les interrogations depuis un
segment réseau isolé, et préférer des adresses IP à des noms d'hôte.
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit

# Toujours interdit, même si une plage autorisée le contient (le plus dangereux : métadonnées cloud, boucle locale).
ALWAYS_DENIED = [
    ipaddress.ip_network(n) for n in (
        "127.0.0.0/8", "::1/128", "169.254.0.0/16", "fe80::/10", "0.0.0.0/8", "224.0.0.0/4", "ff00::/8", "fd00:ec2::/32",
    )
]


class TargetNotAllowed(Exception):
    pass


def _addresses(host: str) -> list[ipaddress._BaseAddress]:
    try:
        return [ipaddress.ip_address(host)]
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise TargetNotAllowed("nom d'hôte non résolu") from exc
    return [ipaddress.ip_address(info[4][0]) for info in infos]


def validate_target_url(url: str, allowed_cidrs: list[str]) -> list[str]:
    """Retourne les adresses résolues si TOUTES sont autorisées ; sinon lève TargetNotAllowed (message sans détail interne)."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise TargetNotAllowed("URL http(s) avec hôte requise")
    if parts.username or parts.password:
        raise TargetNotAllowed("identifiants dans l'URL interdits")
    if not allowed_cidrs:
        raise TargetNotAllowed("interrogation désactivée : aucun réseau autorisé")
    networks = [ipaddress.ip_network(c, strict=False) for c in allowed_cidrs]
    resolved = _addresses(parts.hostname)
    for address in resolved:
        if any(address in denied for denied in ALWAYS_DENIED):
            raise TargetNotAllowed("adresse interdite (boucle locale, lien local ou métadonnées)")
        if not any(address in net for net in networks):
            raise TargetNotAllowed("adresse hors des réseaux autorisés")
    return [str(a) for a in resolved]
