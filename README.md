# SIRH

SIRH international SaaS (multi-entreprises, multi-pays, francophone et anglophone).

- Conception : [docs/architecture.md](docs/architecture.md)
- Règles métier : [docs/regles-metier.md](docs/regles-metier.md)
- Base de données : [docs/database.md](docs/database.md)
- Sécurité : [docs/security.md](docs/security.md)
- Cahier des charges : [docs/cahier-des-charges.md](docs/cahier-des-charges.md)
- Packs pays (squelettes, statut `draft`) : `backend/apps/localization/packs/`

## Démarrage de l'infrastructure (phase 0)
```
cp .env.example .env   # puis changer les mots de passe
docker compose up -d
```
Seuls MySQL, Redis et Nginx sont définis. Backend et frontend arrivent en phase 1.
"# SIRH" 
