# CLAUDE.md : SIRH international

Instructions pour Claude Code sur ce dépôt. Langue de travail : français.

## Projet
SIRH SaaS multi-entreprises, multi-pays. Cibles : pays francophones et anglophones. Pays de paie pilote : Madagascar. Voir `docs/architecture.md` pour la conception.

## Stack
Backend : Python, Django, DRF, MySQL, Redis, Celery. Frontend : Next.js, React, TypeScript, Tailwind, shadcn/ui, TanStack Table/Query, React Hook Form, Zod. Infra : Docker, Nginx, GitLab CI, Pytest, Playwright.

## Règles impératives
- **Ne jamais inventer** une règle fiscale ou sociale. Toute valeur légale vient d'une source citée (`source_url`) et d'un statut `sourced`/`validated` dans le pack pays.
- Isolation multi-tenant stricte : tout modèle métier hérite de `TenantModel`. Aucune requête sans tenant.
- Permissions vérifiées côté backend. Masquer un bouton n'est pas une protection.
- Argent : `Decimal` uniquement, jamais `float`.
- Aucune donnée biométrique brute (gabarits) stockée : uniquement des événements de pointage.
- Logique métier dans `services.py`, lectures dans `selectors.py`, vues fines.
- Ne pas mélanger frontend, backend et base de données ; pas de fichier fourre-tout.
- Chaque fonctionnalité : objectif, fichiers, code, tests, permissions, doc API, impact sur les autres modules.
- Ne pas passer à la phase suivante sans vérifier la cohérence de la précédente.

## Phases
0 squelette (fait) · 1 core/tenants/accounts/audit (fait, hors décisions de politique : voir `docs/phase1-core-tenants-accounts-audit.md`) · 2 organization/employees/contracts (fait côté backend et interface de base ; voir `docs/phase2-organization-employees-contracts.md`) · 3 workflows/leaves/notifications (fait, backend et interface : voir `docs/phase3-workflows.md`, `docs/phase3-leaves.md`, `docs/phase3-notifications.md`, `docs/frontend.md`) · 4 attendance · 5 localization+payroll (noyau livré avant les phases 2 à 4 : voir `docs/payroll-engine.md`) · 6 recruitment/training/reporting.
