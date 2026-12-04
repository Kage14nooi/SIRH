from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.accounts import permissions as perms
from apps.accounts import services
from apps.accounts.models import AccessRole, Membership, Permission, RolePermission, User
from apps.core.tenant_context import tenant_context
from apps.tenants.models import Company


class Command(BaseCommand):
    help = "Données de DÉMONSTRATION (développement uniquement) : une entreprise, un administrateur, un lecteur."

    def add_arguments(self, parser):
        parser.add_argument("--password", required=True)

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo est réservé au développement (DEBUG=False détecté).")
        password = options["password"]
        if Company.objects.filter(name="Demo SARL").exists():
            self.stdout.write("Déjà créé.")
            return

        admin = User.objects.create_user("admin@demo.test", password=password, status="active",
                                         first_name="Aina", last_name="Rakoto")
        company = services.onboard_company(
            owner=admin, name="Demo SARL", legal_name="Demo Société à responsabilité limitée",
            country_code="MG", payroll_currency_code="MGA", default_language_code="fr",
            timezone="Indian/Antananarivo",
        )
        viewer = User.objects.create_user("viewer@demo.test", password=password, status="active")
        with tenant_context(company.id):
            role = AccessRole.objects.create(company=company, name="Lecture entreprise")
            RolePermission.objects.create(role=role, permission=Permission.objects.get(code=perms.tenants_perms.COMPANY_READ))
            Membership.objects.create(company=company, user=viewer, role=role, status="active")
        self.stdout.write(self.style.SUCCESS(f"Démo prête : entreprise {company.public_id}"))
