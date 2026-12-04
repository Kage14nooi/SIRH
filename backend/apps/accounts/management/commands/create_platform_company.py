from django.core.management.base import BaseCommand, CommandError

from apps.accounts import services
from apps.accounts.models import User


class Command(BaseCommand):
    help = "Crée une entreprise et son premier administrateur (amorçage ; pas d'inscription publique)."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--password", required=True)
        parser.add_argument("--name", required=True)
        parser.add_argument("--country", required=True)
        parser.add_argument("--currency", required=True)
        parser.add_argument("--language", default="fr")
        parser.add_argument("--timezone", required=True)

    def handle(self, *args, **o):
        if User.objects.filter(email=o["email"].lower()).exists():
            raise CommandError("Cet utilisateur existe déjà.")
        owner = User.objects.create_user(o["email"], password=o["password"], status="active")
        company = services.onboard_company(
            owner=owner, name=o["name"], country_code=o["country"], payroll_currency_code=o["currency"],
            default_language_code=o["language"], timezone=o["timezone"],
        )
        self.stdout.write(self.style.SUCCESS(f"Entreprise créée : {company.public_id}"))
