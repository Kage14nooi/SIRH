"""Garde anti-biométrie : le SIRH ne reçoit JAMAIS de gabarit, d'image ni de vecteur biométrique (ADR D6).

Principe de minimisation : le rapprochement biométrique a lieu SUR le terminal ; seul l'identifiant résultant et
l'heure nous parviennent. Cette garde est indépendante du fabricant : elle inspecte la charge utile BRUTE avant tout
connecteur. Si elle trouve quoi que ce soit qui ressemble à une donnée biométrique, le lot ENTIER est refusé, rien n'est
stocké (ni la valeur, ni même la charge), et seuls les NOMS de champs fautifs sont journalisés.
"""
from __future__ import annotations

import re
from typing import Any

# Noms de champs qui désignent une donnée biométrique ou une image. Le VALEUR « fingerprint » d'un champ « method »
# est légitime (c'est un libellé) : on n'inspecte que les NOMS de champs et la taille des valeurs.
FORBIDDEN_KEY = re.compile(
    r"(template|minutia|photo|picture|image|jpe?g|png|bmp|biodata|biometric_?data|feature_?vector|embedding|"
    r"enroll|blob|raw_?data|face_?(data|vector|feature|img)|finger_?(data|print_?data|vein|image)|palm_?(data|vein|image)|iris_?(data|code|image))",
    re.IGNORECASE,
)
EXACT_KEYS = {"finger", "fingerprint", "face", "palm", "iris", "voice", "vein", "bio"}
MAX_STRING_LENGTH = 256  # un identifiant ou un horodatage tient en bien moins ; un gabarit ou une image, jamais
MAX_DEPTH = 8


def find_violations(payload: Any) -> list[str]:
    """Liste les noms de champs fautifs (jamais leurs valeurs), au plus 20, tronqués."""
    found: list[str] = []

    def walk(node: Any, path: str, depth: int) -> None:
        if len(found) >= 20:
            return
        if depth > MAX_DEPTH:
            found.append(f"{path}(profondeur excessive)")
            return
        if isinstance(node, dict):
            for key, value in node.items():
                name = str(key)
                here = f"{path}.{name}" if path else name
                if name.lower() in EXACT_KEYS or FORBIDDEN_KEY.search(name):
                    found.append(here[:60])
                else:
                    walk(value, here, depth + 1)
        elif isinstance(node, list):
            for item in node:
                walk(item, f"{path}[]", depth + 1)
        elif isinstance(node, str) and len(node) > MAX_STRING_LENGTH:
            found.append(f"{path}(valeur trop longue)"[:60])
        elif isinstance(node, (bytes, bytearray)):
            found.append(f"{path}(binaire)"[:60])

    walk(payload, "", 0)
    return found[:20]
