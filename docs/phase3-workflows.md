# Phase 3, étape 1 : moteur de workflows (`apps/workflows`)

## Objectif
Moteur générique de validation à étapes, sans connaissance des modules métier. Premiers clients prévus : congés (étape 2), puis contrats et corrections de pointage.

## Modèle
`WorkflowDefinition` (versionnée par `code`, une seule version active) → `WorkflowStep` (position, approbateur, condition) · `WorkflowInstance` (cible `target_type`/`target_id`, version figée, statut `in_progress|approved|rejected|cancelled`) → `WorkflowTask` (assignée à un utilisateur ou à un rôle).
Une seule demande en cours par cible (colonne générée `open_flag`, comme `Assignment`, car MySQL n'a pas d'index unique partiel).

## Règles
- **Approbateur** : `user`, `role` (tout membre actif du rôle), `manager` (N+1 de l'affectation ouverte du demandeur ; refus `workflows.no_approver` s'il n'a pas de compte).
- **Jamais le demandeur** : refus à la création de la tâche et à la décision.
- **Conditions** : `{field, op, value}`, `op` parmi gt/gte/lt/lte/eq/ne, évaluées sur `context` de l'instance. Étape ignorée si fausse ou si la valeur est absente. Pas de code libre.
- **Effet de fin** : gestionnaire enregistré par le module métier (`registry.register(code, on_approved, on_rejected, on_cancelled)` dans `AppConfig.ready`), exécuté dans la transaction de la décision.
- **Nouvelle version** : les demandes en cours gardent leur version.
- Chaque transition publie un événement outbox (donc audit) ; ni commentaire ni valeur métier dans l'outbox.

## API (`/api/v1/workflows`)
| Route | Méthodes | Permission |
|---|---|---|
| `definitions/`, `definitions/{id}/` | GET, POST (nouvelle version) ; GET | `definition.read` / `definition.manage` (sensible, 2FA) |
| `instances/` | GET | `task.act` ; tout voir avec `instance.read`, sinon les siennes et celles à traiter |
| `instances/{id}/cancel/` | POST | `task.act` + être le demandeur |
| `tasks/` (`?status=`) | GET | `task.act` : mes tâches **et celles de mes délégants** (période en cours) |
| `tasks/{id}/approve|reject/` | POST `{comment}` | `task.act` + être l'approbateur ou le délégué du jour (sinon 404) |
| `delegations/` | GET (données `direction=given` et reçues `received`), POST | `task.act` |
| `delegations/{id}/revoke/` | POST (le délégant seulement, sinon 404) | `task.act` |

Tâche (`TaskSerializer`) : `id, instance, step, status, comment, decided_at, created_at` + `escalated`, `escalated_at`, `reminded_at`, `on_behalf_of` (délégant pour qui on a décidé, ou null), `delegated_from` (délégant dont la tâche me est confiée aujourd'hui, ou null).
Étape (lecture et écriture) : `remind_after_hours`, `escalate_after_hours`, `escalate_role` (id de rôle) en plus de `label, approver_kind, approver_user, approver_role, condition`.
Délégation : `id, delegator, delegator_email, delegate, delegate_email, valid_from, valid_to, revoked_at, created_at, direction, active`. Création : `{delegate | delegate_email, valid_from, valid_to}` (un seul des deux) ; le délégant est **toujours** l'utilisateur connecté.

Erreurs `workflows.*` : `no_definition`, `unknown_code`, `condition_invalid`, `steps_required`, `approver_invalid`, `timing_invalid`, `no_approver`, `self_approval`, `not_assignee`, `task_closed`, `already_open`, `instance_closed`, `not_requester`, `dates_invalid`, `delegate_invalid`, `delegation_overlap`, `delegation_chain`, `delegation_closed`, `not_delegator`.

## Rappels et escalade (beat Celery)
Tâche `apps.workflows.tasks.process_overdue_tasks` (toutes les 300 s, file `default`) : par entreprise, par pages, chaque tâche sous verrou (`skip_locked`), idempotente.
- **Rappel** : `step.remind_after_hours` heures après la création ; **un seul** (`reminded_at`) ; événement `workflow_task.reminder`, destinataire = l'assigné (ou les membres du rôle, hors demandeur).
- **Escalade** : `step.escalate_after_hours` ; **une seule fois** (`escalated_at`) vers le **responsable (N+1) de l'approbateur** (compte membre actif, jamais le demandeur) ; sinon vers le rôle de repli `step.escalate_role` ; sinon **rien n'est inventé** : la tâche reste en place et `workflow_task.escalation_failed` est publié **une fois** (`escalation_failed_at`). État de la **tâche** : l'instance reste `in_progress`. L'historique reste (`escalated_from_user/role`) ; l'ancien approbateur perd la main, il est notifié, ainsi que le nouveau (et ses délégués du jour).
- Validation à la définition : heures entre 1 et 2160, rappel < escalade, repli exige un délai (`timing_invalid`).
- Un rôle ne se résout pas en N+1 : une tâche assignée à un rôle ne s'escalade que vers `escalate_role` (différent du rôle courant).

## Délégation
Un utilisateur confie **ses** tâches (nommées ou issues de ses rôles) à un autre **membre actif** pour une période (dates incluses), via `POST delegations/` ; personnelle (pas de création pour autrui).
- **Un seul niveau** : pas de chaîne (`delegation_chain` : un délégué ne délègue pas, on ne délègue pas à quelqu'un qui délègue), pas de chevauchement pour un même délégant (`delegation_overlap`).
- Le délégué voit les tâches du délégant dans `tasks/` et décide ; `decided_by` = délégué, `on_behalf_of` = délégant (audit). Le délégant garde la main.
- **Jamais sa propre demande** : une tâche d'une demande dont le délégué (ou le délégant) est le demandeur n'est ni visible ni décidable par délégation.
- Délégué inconnu, suspendu, soi-même ou d'une autre entreprise : **même erreur** (`delegate_invalid`, pas d'oracle sur les comptes). Recherche par `delegate_email` faute d'annuaire ouvert aux employés.
- Notifications : le délégué est prévenu des tâches créées pendant la délégation, de la création et de la révocation ; le délégant, des décisions prises à sa place.

## Événements de notification ajoutés
`workflow_task.reminder`, `workflow_task.escalated`, `workflow_task.escalation_failed` (aucun destinataire, audit seul), `workflow_delegation.created|revoked`, et `workflow_task.approved|rejected` (délégant seulement, quand on décide à sa place). Paramètres de notification : liste blanche étendue à `valid_from`, `valid_to` (dates, non sensibles).

## Tests
`apps/workflows/tests/` : `test_workflows.py` (moteur, API, isolation), `test_overdue.py` (rappel unique, escalade N+1 / repli / échec unique / jamais le demandeur, idempotence, tenants, outbox, beat), `test_delegation.py` (période, révocation, un niveau, délégué valide, demandeur, rôle, API personnelle, isolation, audit). Fixture commune dans `conftest.py`.

## Impact et limites
- Dépendances : `workflows -> core, tenants, accounts, employees` (ajouté au test d'architecture).
- **Non fait** : contrats `in_validation` (branchement du handler), notifications par courriel, délégation par catégorie de demande, escalade multi-niveaux (N+2 et au-delà)  ; migrations et colonne générée éprouvées sur MySQL 8.4 (tests sur la base `test_sirh`). Concurrence de deux délégations créées simultanément pour le même délégant : non verrouillée (la vérification de chevauchement est faite en service).
- Le code d'un type de demande doit être enregistré par un module avant de pouvoir créer une définition.
