"""Connecteurs de pointeuses. L'import enregistre les connecteurs livrés ; en ajouter un = l'importer ici."""
from . import generic_json, http_pull, registry  # noqa: F401

__all__ = ["registry"]
