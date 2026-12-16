# Phase 3, étape 3 : notifications (`apps/notifications`)

## Objectif
Notifications **intégrées à l'application** (boîte de réception) alimentées par l'outbox : tâche d'approbation reçue, demande approuvée ou rejetée.

## Conception
- Aucune app métier n'importe `notifications`. Un producteur nomme ses destinataires dans l'événement outbox : `changes["notify"] = [user_id, …]`. Le relais (`core.relay`) appelle `notifications.handlers.notify_from_outbox`, comme pour l'audit.
- **Garde-fous** : seuls les membres *actifs* de l'entreprise de l'événement sont notifiés (un producteur fautif ne peut pas notifier un autre tenant) ; idempotent (`uq_notification_event_user`) ; seuls `code, target_type, target_id, step, version` sont copiés dans `params` (liste blanche : rien de sensible ne passe) ; événement sans entreprise ignoré.
- **Pas de texte stocké** : `kind` (type d'événement) + `params`. Le texte est rendu côté interface dans la langue de l'utilisateur (fr/en).
- Les effets sont asynchrones : un échec de notification n'annule jamais la décision métier (l'événement est rejoué, 5 essais, puis `failed` avec alerte, comme l'audit).

## Événements qui notifient aujourd'hui
| Événement | Destinataires |
|---|---|
| `workflow_task.assigned` | l'approbateur, ou les membres actifs du rôle (hors demandeur) |
| `workflow.approved`, `workflow.rejected` | le demandeur |
| `workflow.cancelled` | personne (le demandeur l'a provoquée) |
| `workflow_task.reminder`, `workflow_task.escalated` | l'assigné (rappel), le nouvel assigné (escalade) |
| `workflow_delegation.created`, `workflow_delegation.revoked` | délégué et délégant (voir `docs/phase3-workflows.md`) |

## API (`/api/v1/notifications`), permission `notifications.inbox.use`
`GET /` (`?unread=1`), `GET unread-count/`, `POST {id}/read/`, `POST read-all/`. Chacun ne voit et ne modifie que les siennes (celle d'un autre = 404).

## Rôle système « Employé » : droits « pour soi »
`permission_registry.register(..., employee=(codes))` : chaque app déclare les permissions du rôle Employé (jamais sensibles ni de gestion/approbation ; validé au chargement). Aujourd'hui : `leaves.request.create`, `leaves.type.read`, `workflows.task.act`, `notifications.inbox.use`. **Les entreprises existantes** doivent rejouer `provision_system_roles` pour recevoir ces droits (idempotent).

## Tests
`apps/notifications/tests/test_notifications.py` : destinataires membres seulement, rejeu sans doublon, liste blanche, API personnelle et isolation, rôle Employé, registre, parcours complet workflow → notifications.

## Limites
- **Pas de courriel, SMS ni push** : canal et fournisseur non décidés (configuration SMTP, consentement, modèles par langue) ; à trancher avant de les construire.
- Pas de préférences utilisateur, de regroupement, d'expiration/purge ni de notification en temps réel (la liste se rafraîchit à la demande).
- Les congés (`leave_request.*`) ne notifient pas encore directement : le demandeur et l'approbateur sont déjà couverts par les événements du moteur.
- Interface : cloche dans la barre du haut (compteur, liste des 20 dernières, « tout marquer lu », texte rendu en fr/en à partir de `kind` + `params`), rafraîchissement toutes les 60 s. Un `kind` inconnu s'affiche en texte générique.
