# Phase 1 : core, tenants, accounts, audit

Statut : **phase 1 terminée côté code** (isolation, authentification, 2FA, invitations, rôles et accès, sessions, audit, outbox). Restent uniquement des décisions de politique (voir fin de document).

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

## Ajouts de fin de phase
- **Registre de permissions** (`core/permission_registry.py`) : chaque app déclare son catalogue ; plus d'import inversé entre apps (vérifié par `core/tests/test_dependencies.py`, qui remplace `import-linter`).
- **2FA obligatoire pour les permissions sensibles** (paie, gestion des accès, audit) : `ENFORCE_2FA_FOR_SENSITIVE`, forcé en production ; `/me` renvoie `two_factor_required` et l'interface affiche une bannière.
- **Sessions actives** : liste, révocation d'une session, révocation des autres ; clé de session stockée chiffrée. **Changement de mot de passe** (mot de passe actuel exigé, échecs comptés, autres sessions révoquées, e-mail d'alerte).
- **Cache de permissions par requête** (une seule évaluation par requête, vidé après toute modification d'accès).
- **Immuabilité garantie par la base** (triggers MySQL) : `audit_log`, historique de calcul et paiement en ajout seul ; bulletins, lignes et instantanés figés dès l'approbation. Vérifié avec l'utilisateur SQL applicatif. Prérequis serveur : `log_bin_trust_function_creators=1` (voir `docker-compose.yml`).
- **Infrastructure** : services backend, worker, beat, frontend, Nginx durci ; pipeline CI ; schéma OpenAPI sans avertissement.

## Décisions à prendre (non techniques)
1. **Chiffrement des champs** : clé globale provisoire (secret TOTP, sessions) ; politique par tenant et rotation à décider.
2. **Stockage des fichiers** (bulletins PDF, pièces) : disque, S3 compatible ou autre.
3. **Rétention** des données de pointage et de paie par pays (avis juridique).
4. Premier modèle de terminal de pointage (voir `docs/biometric-integration.md`).
5. Limites connues : pas de liste d'appareils « de confiance », pas de contrôle de mots de passe compromis, SSO prévu mais non réalisé.
