# SIRH

SIRH SaaS international (multi-entreprises, multi-pays, francophone et anglophone). Pays de paie pilote : Madagascar.
Backend Django/DRF + MySQL + Redis + Celery, frontend Next.js/React/TypeScript, le tout derrière Nginx.

## Démarrer (développement)
Prérequis : Docker (Compose v2).
```
cp .env.example .env        # puis remplacer TOUTES les valeurs « change-me » (clé Fernet : voir le commentaire du fichier)
docker compose up -d --build
```
Le backend applique les migrations et synchronise les permissions au démarrage. Application : `http://localhost:${HTTP_PORT}` (8080 par défaut ; mettre la même valeur dans `FRONTEND_URL`).

Données de démonstration (fictives, `DEBUG` requis) :
```
docker compose exec backend python manage.py seed_demo    --password '<mot de passe>'
docker compose exec backend python manage.py seed_demo_hr --password '<mot de passe>'
```
Comptes : `admin@demo.test` (administrateur), `approbateur@demo.test` (administrateur, second approbateur), `viewer@demo.test` (lecture de l'entreprise seule). `seed_demo_hr` crée 4 employés, 2 départements, 2 postes, 2 types de contrat et 3 contrats dont un brouillon à approuver.

## Ce qui fonctionne
| Module | Backend | Interface |
|---|---|---|
| Accès : connexion, 2FA TOTP, invitations, sessions, rôles et permissions, audit | oui | oui |
| Entreprise et établissements | oui | oui |
| Organisation (départements en arbre, postes) | oui | oui |
| Employés (cycle de vie, affectations datées, données sensibles chiffrées) | oui | liste, création, embauche, suspension, sortie |
| Contrats (types, quatre yeux, rémunération datée) | oui | liste, création, approbation, suspension, rupture |
| Pointage biométrique (équipements, ingestion signée, présences, anomalies, corrections) | oui | non |
| Noyau de paie et localisation (packs pays) | oui (noyau) | non |
| Congés, workflows, notifications, recrutement, formation, reporting | non | non |

Limites connues, décisions ouvertes et écarts : voir les documents de phase ci-dessous. Aucune règle fiscale ou sociale n'est inventée : les packs pays restent à l'état `draft` tant qu'une source n'est pas citée.

## Tests
```
# Backend (SQLite par défaut ; MySQL réel : DJANGO_SETTINGS_MODULE=config.settings.test_mysql)
docker build -t sirh-backend-dev backend
docker run --rm -v "$PWD/backend:/app" sirh-backend-dev python -m pytest -q
# Frontend : typecheck, lint, tests unitaires (dans frontend/) : npm run typecheck && npm run lint && npm test
# E2E (pile démarrée et données de démonstration chargées) : frontend/e2e, E2E_BASE_URL et E2E_PASSWORD
# Contrôles d'infrastructure : infrastructure/security/verify.sh http://localhost:8080
```

## Documentation
- Conception : [architecture](docs/architecture.md), [règles métier](docs/regles-metier.md), [base de données](docs/database.md), [cahier des charges](docs/cahier-des-charges.md)
- Sécurité : [sécurité](docs/security.md), [audit de sécurité](docs/security-audit.md)
- Phase 1 : [socle, tenants, accès, audit](docs/phase1-core-tenants-accounts-audit.md)
- Phase 2 : [organisation, employés, contrats](docs/phase2-organization-employees-contracts.md)
- Pointage : [intégration biométrique](docs/biometric-integration.md), [vie privée par juridiction](docs/biometric-privacy.md)
- Paie : [moteur de paie](docs/payroll-engine.md)
- Frontend : [frontend](docs/frontend.md), [système de design](docs/frontend-design-system.md)
- Règles de travail du dépôt : [CLAUDE.md](CLAUDE.md)
