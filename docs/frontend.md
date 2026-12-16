# Frontend (Next.js)

Statut : **socle livré** (design system, layout, navigation dynamique, authentification, 2FA, entreprise/établissements, utilisateurs, rôles, audit, paramètres). Les modules métier (employés, contrats, congés, présences, paie, workflows) ne sont **pas** branchés : leur backend n'existe pas encore (phases 2 à 6). Leurs routes affichent une page d'attente et leurs entrées de menu restent masquées tant que les permissions correspondantes n'existent pas.

## Pile
Next.js 15 (App Router), React 19, TypeScript strict (`noUncheckedIndexedAccess`), Tailwind 3, composants de style shadcn/ui (Radix), TanStack Query et Table, React Hook Form, Zod, next-intl (fr / en), Sonner.

## Organisation par fonctionnalités
```
src/
  app/                      routes : (auth) connexion ; (app) espace connecté ; [module] modules planifiés
  features/<module>/        api.ts, schemas.ts (Zod), components/  : auth, company, users, roles, audit, settings, dashboard
  components/ui/            design system (Button, Input, Card, Dialog, Table, Badge, Alert, Field…)
  components/layout/        AppShell, Sidebar, Topbar, MobileNav, PageHeader, RequirePermission
  components/data-table/    DataTable serveur + useTableParams (état dans l'URL) + SearchInput
  lib/api/                  client HTTP unique, ApiError, traduction des erreurs
  lib/                      permissions, navigation (registre), company-store, forms
  messages/                 fr.json, en.json (clés typées : une clé inexistante casse tsc)
  types/                    domain.ts (types d'API), api.generated.ts (OpenAPI), contract.check.ts
```
Règle : un module métier = un dossier `features/<nom>` + une ligne dans `lib/navigation.ts`.

## Sécurité des sessions (côté navigateur)
- **Aucun jeton dans le JavaScript.** La session est un cookie `HttpOnly`, `SameSite=Lax`, posé par Django ; le navigateur et l'API partagent le même domaine (Nginx).
- **CSRF** : cookie `csrftoken` + en-tête `X-CSRFToken` sur toute méthode non sûre (le client récupère le cookie au besoin). Le backend impose le CSRF aussi sur le login et les POST publics.
- **Entreprise active** : en-tête `X-Company-Id` (UUID public, simple préférence mémorisée en cookie). Le backend revérifie l'accès actif à **chaque** requête ; un accès révoqué renvoie `403 tenant.forbidden` et l'interface se recale.
- **Expiration** : toute réponse `not_authenticated` vide le cache et renvoie à `/login?next=…` ; `next` n'accepte que des chemins internes (anti open-redirect, testé).
- `middleware.ts` redirige vers `/login` quand le cookie de session est absent : c'est de l'**ergonomie, pas une protection**.
- En-têtes de sécurité (`X-Frame-Options`, `nosniff`, `Referrer-Policy`, `Permissions-Policy`). Une CSP stricte avec nonces reste à faire.

## Permissions : ce que fait (et ne fait pas) l'interface
L'API `/me` renvoie les permissions effectives de l'entreprise active. L'interface s'en sert pour **masquer** menus, boutons et appels inutiles. Elle ne décide rien : chaque action est revérifiée par le backend (testé en e2e : une page interdite ouverte à la main reçoit `403` de l'API). Aucune règle de paie ni de droit n'est calculée côté client.

## Tables
Pagination, tri, recherche et filtres sont **côté serveur** (paramètres DRF `page`, `page_size`, `ordering`, filtres). L'état vit dans l'URL : liens partageables, retour arrière fidèle. Recherche avec anti-rebond.

## Formulaires et erreurs
React Hook Form + Zod pour le retour immédiat (les messages Zod sont des clés i18n). Le backend reste l'autorité : ses erreurs de validation (`400 validation.error`) sont reportées sur les champs ; les autres erreurs sont traduites depuis leur `code` stable (`errors.*`), avec le `request_id` ajouté pour les erreurs 5xx.

## Contrat d'API typé
`npm run api:types` génère `src/types/api.generated.ts` depuis `openapi/schema.yml` (export drf-spectacular). `types/contract.check.ts` vérifie à la compilation que les types de domaine restent compatibles avec le schéma : une dérive du backend fait échouer `npm run typecheck` (cela a déjà détecté deux écarts pendant le développement).

## Commandes (via Docker, sans Node local)
```
docker run --rm -v "$PWD/frontend:/app" -v sirh_fe_nm:/app/node_modules -w /app node:22-alpine sh -c "npm ci && npm run typecheck && npm run lint && npm test && npm run build"
```
Tests e2e (Playwright, pile complète démarrée) : voir `frontend/e2e/`.

## Limites connues
- Pas de CSP stricte ; pas de liste des sessions actives (non exposée par le backend).
- Le choix du périmètre « établissement / département » à l'invitation attend le module Organisation (phase 2).
- Pas encore de tests de non-régression visuelle ; accessibilité vérifiée par conception (labels, `aria-*`, focus visible, `prefers-reduced-motion`) mais pas par un audit outillé.

## Phase 3 : congés, approbations, notifications
- **Congés** (`/leaves`) : mes soldes et mes demandes (routes « mine », droit `leaves.request.create` seul), nouvelle demande, annulation. `/leaves/team` (lecture à périmètre), `/leaves/balances` (crédit/correction avec motif, droit `leaves.balance.manage`), `/leaves/types` (catalogue). Les jours décomptés sont saisis : aucun calendrier légal n'est codé.
- **Approbations** (`/workflows`) : tâches à traiter ou historique (approuver/rejeter avec commentaire, résumé fourni par le module métier, badges escaladée/déléguée), délégations personnelles, suivi des demandes. `/workflows/definitions` : liste et création de circuits (étapes responsable/rôle/personne, condition « au-delà de N jours », rappel et escalade en heures).
- **Cloche** (barre du haut) : voir `docs/phase3-notifications.md`.
- Les droits affichés ne sont qu'un confort : le backend refuse toute action non autorisée. Les types de `domain.ts` sont vérifiés contre le schéma par `contract.check.ts`.
- Régénération du schéma : `python manage.py spectacular --settings=config.settings.test --fail-on-warn --file schema.yml` puis `npm run api:types`.
