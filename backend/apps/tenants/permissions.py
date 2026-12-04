"""Codes de permission du module tenants (catalogue consolidé dans accounts.permissions)."""
COMPANY_READ = "tenants.company.read"
ESTABLISHMENT_READ = "tenants.establishment.read"
ESTABLISHMENT_CREATE = "tenants.establishment.create"

CATALOG = [
    (COMPANY_READ, "Consulter l'entreprise"),
    (ESTABLISHMENT_READ, "Consulter les établissements"),
    (ESTABLISHMENT_CREATE, "Créer un établissement"),
]
