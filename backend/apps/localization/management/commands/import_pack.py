from django.core.management.base import BaseCommand, CommandError

from apps.localization.pack_import import PackError, import_pack


class Command(BaseCommand):
    help = "Importe packs/<ISO>/pack.yml comme jeu de règles BROUILLON (jamais validé par import)."

    def add_arguments(self, parser):
        parser.add_argument("country", help="Code ISO du pays, ex. ZZ")

    def handle(self, *args, country, **options):
        try:
            rule_set = import_pack(country)
        except PackError as exc:
            raise CommandError(str(exc)) from exc
        flag = " FICTIF (simulation uniquement)" if rule_set.is_fictional else ""
        self.stdout.write(self.style.SUCCESS(f"Importé : {rule_set}{flag}"))
