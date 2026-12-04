# Règles métier transverses

Statut : à valider avec le métier. Les règles légales par pays ne sont PAS ici : elles vivent dans les packs (`backend/apps/localization/packs/<ISO>/pack.yml`).

## Packs pays
- Statuts : `draft` → `sourced` (valeurs + `source_url`) → `validated` (relu par un expert du pays).
- La paie n'est activable en production que pour un pack `validated`.
- Valeurs datées (`valid_from`/`valid_to`) ; un calcul passé doit être rejouable à l'identique.
- Jours fériés pré-remplis = suggestions, toujours modifiables et à valider par le client.
- Un pays sans pack de paie : Core HR disponible, paie indisponible.

## Employés
- Cycle de vie : candidat → embauché → actif → suspendu → sorti.
- Ouvert : plusieurs contrats simultanés ? plusieurs établissements ? (à décider)

## Paie
- Une paie clôturée est immuable ; toute correction est une régularisation sur une période suivante.
- Séparation des tâches : qui saisit ne valide pas.
- Calculs en `Decimal`, arrondi défini par pack, nombre de décimales selon la devise.

## Pointage
- Événement unique par `(terminal, id terminal, horodatage, sens)`.
- Corrections manuelles tracées et soumises à workflow.
- Aucun gabarit biométrique stocké.

## Accès
- Rôle + périmètre (entreprise, établissement, département, subordonnés, soi-même).
- Espace employé : profil, bulletins, congés, demandes ; rien d'autre.
