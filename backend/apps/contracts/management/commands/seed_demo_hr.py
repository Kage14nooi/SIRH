from datetime import date

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import AccessRole, Membership, User
from apps.core.tenant_context import tenant_context
from apps.employees import services as emp
from apps.employees.models import Employee
from apps.organization import services as org
from apps.tenants import services as tenants
from apps.tenants.models import Company, Establishment

from apps.contracts import services as contracts

PEOPLE = [  # données FICTIVES, identifiées comme telles
    ("D001", "Hery", "Randria", "IT", "DEV", None),
    ("D002", "Lalao", "Rasoa", "IT", "DEV", "D001"),
    ("D003", "Tiana", "Andria", "RH", "RHG", None),
]


class Command(BaseCommand):
    help = "Données RH de DÉMONSTRATION (fictives) : organisation, employés, contrats. À lancer après seed_demo."

    def add_arguments(self, parser):
        parser.add_argument("--password", required=True, help="Mot de passe du compte approbateur de démonstration")

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo_hr est réservé au développement (DEBUG=False détecté).")
        company = Company.objects.filter(name="Demo SARL").first()
        if company is None:
            raise CommandError("Lancez d'abord seed_demo.")
        admin = User.objects.get(email="admin@demo.test")
        approver, _ = User.objects.get_or_create(email="approbateur@demo.test", defaults={"status": "active", "first_name": "Voahangy", "last_name": "Approbation"})
        approver.set_password(options["password"])
        approver.save()
        with tenant_context(company.id):
            if Employee.objects.exists():
                self.stdout.write("Déjà créé.")
                return
            role = AccessRole.objects.get(name="Administrateur")
            Membership.objects.get_or_create(company=company, user=approver, role=role, scope_type="company", defaults={"status": "active"})
            hq = Establishment.objects.first() or tenants.create_establishment(code="HQ", name="Siège (Antananarivo)")
            depts = {c: org.create_department(code=c, name=n, establishment_public_id=hq.public_id) for c, n in (("IT", "Informatique"), ("RH", "Ressources humaines"))}
            positions = {c: org.create_position(code=c, title=t) for c, t in (("DEV", "Développeur"), ("RHG", "Gestionnaire RH"))}
            cdi = contracts.create_type(code="CDI", label="Durée indéterminée")
            contracts.create_type(code="CDD", label="Durée déterminée", is_fixed_term=True)
            start = date(2026, 1, 5)
            made = {}
            for matricule, first, last, dept, pos, manager in PEOPLE:
                e = emp.create_employee(matricule=matricule, first_name=first, last_name=last, work_email=f"{first.lower()}@demo.test")
                emp.hire(e, hire_date=start)
                e.refresh_from_db()
                emp.activate(e)
                e.refresh_from_db()
                emp.assign(e, establishment_public_id=hq.public_id, department_public_id=depts[dept].public_id,
                           position_public_id=positions[pos].public_id, manager_public_id=made[manager].public_id if manager else None, valid_from=start)
                made[matricule] = e
                contract = contracts.create_contract(actor=admin, employee_public_id=e.public_id, establishment_public_id=hq.public_id,
                                                     contract_type_public_id=cdi.public_id, start_date=start)
                contracts.add_salary(contract, actor=admin, base_amount="1500000", period_unit="month", valid_from=start)
                if matricule != "D003":  # D003 reste en brouillon : à approuver depuis l'interface
                    contracts.activate(contract, actor=approver)
            emp.create_employee(matricule="D004", first_name="Mamy", last_name="Candidat")
        self.stdout.write(self.style.SUCCESS("Démo RH prête : 4 employés, 3 contrats (1 brouillon à approuver)."))
