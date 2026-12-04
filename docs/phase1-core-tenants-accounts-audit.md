# Phase 1 : core, tenants, accounts, audit

Statut : **tranche 1 implémentée** (socle d'isolation, authentification par session, RBAC, outbox, audit). Voir « Reste à faire » avant de déclarer la phase terminée.

## Objectif
Garantir l'isolation multi-tenant en échec fermé, authentifier par session serveur, évaluer les permissions côté backend, journaliser de façon immuable via l'outbox.

## Fichiers (backend/apps)
| App | Contenu |
|---|---|
| `core` | `tenant_context`, `managers.TenantManager`, `models.TenantModel` + `OutboxEvent`, `events.publish`, `relay`, `tasks`, `exceptions` (format d'erreur), `middleware.RequestContextMiddleware` |
| `tenants` | `Company` (tenant), `Establishment`, services/selectors/vues `company/`, `establishments/` |
| `accounts` | `User` (global), `Permission`, `AccessRole`, `RolePermission`, `Membership`, `services` (login, verrouillage, `onboard_company`), `permission_service`, `api_permissions.RequirePermission`, `middleware.TenantMiddleware` |
| `audit` | `AuditLog` append-only, handler branché sur le relais de l'outbox |

Dépendances : `core → tenants → accounts` ; `audit` n'est importé par aucune app (alimenté par l'outbox).

## Comportements
- **Tenant** : en-tête `X-Company-Id` (UUID public) + accès actif revérifié à chaque requête. En-tête invalide ou non autorisé : `403 tenant.forbidden`. Sans en-tête : pas de tenant, tout accès à un `TenantModel` lève `TenantNotSet` → `400 tenant.required`.
- **Objet d'un autre tenant** : `404` (le manager filtre, aucune fuite d'existence).
- **Permissions** : refus par défaut. Une vue déclare `required_permission` (code ou dict méthode→code). Testé en CI (`test_architecture`).
- **Login** : message identique pour email inconnu / mauvais mot de passe ; verrouillage 15 min après 5 échecs ; limitation de débit `10/min` sur `auth/login`.
- **Session** : cookie HttpOnly/SameSite=Lax, stockée dans Redis ; un compte désactivé perd sa session immédiatement.
- **Audit** : les services publient dans l'outbox (même transaction) ; le relais (Celery beat, 5 s) crée les lignes `audit_log`. `AuditLog` refuse update/delete (instance, queryset).

## API (`/api/v1`)
| Méthode | Route | Permission |
|---|---|---|
| GET | `auth/csrf/` | publique |
| POST | `auth/login/` | publique (throttle) |
| POST | `auth/logout/` | connecté |
| GET | `me/` | connecté (renvoie entreprises et permissions effectives de l'entreprise active) |
| GET | `company/` | `tenants.company.read` |
| GET / POST | `establishments/` | `tenants.establishment.read` / `.create` |
| GET | `establishments/{id}/` | `tenants.establishment.read` |
| GET | `roles/` | `accounts.role.read` |
| GET | `memberships/` (filtres `status`, `scope_type`) | `accounts.membership.read` |
| GET | `schema/`, `docs/` (OpenAPI, Swagger) | connecté |

Listes : pagination par page (`page`, `page_size`, max 100), tri `?ordering=`, filtres déclarés explicitement (`?search=`, `?status=`). Les `FilterSet` ne doivent pas utiliser `Meta.fields` : cela interroge le manager par défaut à l'import, et le `TenantManager` échoue hors tenant (test de régression `test_import_without_tenant`).

Erreurs : `{code, message, details, request_id}`.

## Tests (`pytest`, 37)
Isolation du manager, écriture inter-tenant refusée, 404 inter-tenant, révocation immédiate, matrice permission × méthode, login/verrouillage/énumération, immuabilité de l'audit, outbox (relais, reprise, échec définitif), tests d'architecture (modèles sans `TenantModel`, vues sans permission).

## Impact sur les autres modules
- Tout futur modèle métier hérite de `TenantModel` (sinon le test d'architecture échoue).
- Tout futur endpoint déclare `required_permission` et ajoute ses codes à `accounts/permissions.py`.
- Les selectors métier utiliseront `accounts.selectors.membership_scopes` pour filtrer le périmètre dans le SQL.
- Les services publient leurs événements avec `core.events.publish` ; jamais de valeur sensible dans `changes`.

## Écarts et limites connus
- Les tests tournent sur SQLite ; les migrations ont aussi été vérifiées sur MySQL 8.4 (voir état ci-dessous).
- `outbox_event.company_id` rendu nullable (événements de connexion sans entreprise) : `10_transverse.sql` mis à jour.
- IP : `REMOTE_ADDR` seulement ; l'IP réelle derrière Nginx demande une liste de proxys de confiance.

## Reste à faire (phase 1)
1. 2FA TOTP + codes de secours (modèle prêt, flux non codé).
2. Invitation d'utilisateur, activation, réinitialisation de mot de passe.
3. Gestion des rôles et accès (endpoints), liste/révocation des sessions actives.
4. Endpoint de lecture de l'audit (`audit.log.read`).
5. Cache de la matrice de permissions (aujourd'hui 2 requêtes par appel protégé).
6. Services `backend` / `worker` / `beat` dans `docker-compose.yml`, CI GitLab, `import-linter`, schéma OpenAPI.
7. Décisions ouvertes de `architecture.md` §13 (chiffrement des champs, stockage fichiers, rétention).
