# Phase 3, étape 2 : congés (`apps/leaves`)

## Objectif
Demandes de congé validées par le moteur de workflows (`docs/phase3-workflows.md`), avec un solde tenu dans un journal en ajout seul.

## Aucune règle légale codée
Types de congé **propres à l'entreprise** ; acquisition, plafonds, report, jours ouvrés/fériés, ancienneté : **non codés**. Les crédits de solde sont saisis par les RH (motif obligatoire) ; le nombre de jours décomptés est saisi par le demandeur (positif, par pas de 0,5, au plus la durée de la période). Ces règles viendront des packs pays avec `source_url` et statut `sourced`/`validated` (règle `CLAUDE.md`).

## Modèle
`LeaveType` (`requires_balance`, `is_paid`) · `LeaveRequest` (`pending|approved|rejected|cancelled`, lien vers l'instance de workflow) · `LeaveLedgerEntry` (journal signé : `credit`, `adjustment`, `debit`, `reversal`, jamais modifié).
Solde = somme du journal ; **disponible = solde − demandes en attente** (les jours demandés sont réservés).

## Flux
1. `POST leaves/requests/` : le demandeur est l'employé lié à son compte (actif). Contrôles : période, jours, chevauchement avec une demande en attente ou approuvée, solde disponible (si `requires_balance`). La ligne de l'employé est verrouillée (concurrence). Le workflow `leave.request` démarre ; s'il n'existe pas ou si le responsable est introuvable, tout est annulé (`workflows.no_definition`, `workflows.no_approver`).
2. Approbation : débit au journal. Rejet : rien, les jours réservés sont libérés. Gestionnaires exécutés dans la transaction de la décision.
3. Annulation par le demandeur : en attente (annule le workflow) ou approuvée et pas encore commencée (écriture `reversal`).

**Prérequis d'exploitation** : créer une définition `leave.request` (`POST workflows/definitions/`) avant la première demande. Condition utilisable : `{"field": "days", "op": "gt", "value": 5}`.

## API (`/api/v1`)
| Route | Méthodes | Permission |
|---|---|---|
| `leave-types/`, `leave-types/{id}/` | GET, POST ; PATCH | `leaves.type.read` / `.manage` |
| `leaves/requests/` (`?status=`) | GET (périmètre), POST | `leaves.request.read` / `.create` |
| `leaves/requests/{id}/cancel/` | POST (sa propre demande, sinon 404) | `leaves.request.create` |
| `leaves/balances/` (`?employee=`) | GET (périmètre) | `leaves.balance.read` |
| `leaves/requests/mine/` (`?status=`), `leaves/balances/mine/` | GET, mes demandes et mes soldes (aucun périmètre à interpréter) | `leaves.request.create` |
| `leaves/balances/adjust/` | POST `{employee, leave_type, days, reason, kind}` | `leaves.balance.manage` (sensible) |

Lecture à périmètre comme pour `employees` (entreprise, établissement, département, subordonnés, soi), filtrée dans le SQL. Erreurs `leaves.*` : `no_employee`, `employee_not_active`, `type_not_found`, `dates_invalid`, `days_invalid`, `overlap`, `insufficient_balance`, `not_requester`, `not_cancellable`, `reason_required`, `type_code_taken`.

## Données et audit
Le motif de la demande et celui des crédits ne vont **jamais** dans l'outbox (testé) ; les événements portent type, dates et jours.

## Résumé pour l'approbateur
Le module enregistre un `describe` auprès du moteur : la tâche d'approbation expose `summary` (employé, type, dates, jours), jamais le motif. Un résumé en échec ne casse pas la liste des tâches.

## Interface (`/leaves`, `/leaves/team`, `/leaves/balances`, `/leaves/types`)
Mes soldes et demandes, nouvelle demande, annulation ; demandes de l'équipe, soldes avec crédit/correction RH (motif obligatoire), catalogue des types. Voir `docs/frontend.md`.

## Impact et limites
- Dépendances : `leaves -> core, tenants, accounts, employees, workflows`.
- **Non fait** : jours ouvrés et jours fériés, acquisition automatique, report/expiration, congés en demi-journée datée, arrêt maladie et justificatifs, impact sur la paie (`leaves -> payroll`), calendrier d'équipe, branchement des demandes de congé sur la sortie d'un employé.
- Une demande approuvée dont les dates sont passées ne s'annule pas.
- Tests exécutés sur MySQL 8.4 (base `test_sirh`) : les migrations, dont la colonne générée suivant le modèle d'`Assignment`, y sont éprouvées.
