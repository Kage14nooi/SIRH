"""Adresse IP du client derrière un reverse proxy, sans se laisser tromper par un en-tête forgé.

Règle : on ne croit QUE les `hops` dernières entrées de X-Forwarded-For, c'est-à-dire celles
ajoutées par NOS proxys. Tout ce qui est à gauche vient du client et est falsifiable. Nginx
écrase l'en-tête avec $remote_addr (voir infrastructure/nginx/default.conf), donc avec hops=1
la dernière entrée est l'IP réellement vue par Nginx. hops=0 : aucun proxy, REMOTE_ADDR seul.
"""
import ipaddress


def client_ip(meta: dict, hops: int) -> str | None:
    remote = meta.get("REMOTE_ADDR")
    if hops <= 0:
        return remote
    forwarded = [p.strip() for p in meta.get("HTTP_X_FORWARDED_FOR", "").split(",") if p.strip()]
    if len(forwarded) < hops:
        return remote  # en-tête absent ou trop court : on ne devine pas
    candidate = forwarded[-hops]
    try:
        return str(ipaddress.ip_address(candidate))  # valide : refuse tout texte arbitraire
    except ValueError:
        return remote
