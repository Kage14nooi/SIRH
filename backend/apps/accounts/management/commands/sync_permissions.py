from django.core.management.base import BaseCommand

from apps.accounts import services
from apps.core.tenant_context import tenant_context
from apps.tenants.models import Company


class Command(BaseCommand):
    help = "Synchronise le catalogue de permissions et complète les rôles système de chaque entreprise."

    def handle(self, *args, **options):
        services.sync_permission_catalog()
        for company in Company.objects.all():
            with tenant_context(company.id):
                services.provision_system_roles(company)
        self.stdout.write(self.style.SUCCESS("Permissions synchronisées."))
