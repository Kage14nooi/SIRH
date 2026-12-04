# Base de données

MySQL 8.4, utf8mb4. Base partagée ; chaque table métier porte `company_id` (voir `architecture.md` §2).

## Conventions
- Clés primaires : BIGINT auto-incrément (ou UUID exposé en API, à décider).
- Tous les modèles métier : `company_id` (FK indexée), `created_at`, `updated_at`, `created_by`.
- Index composites commençant par `company_id`. Unicités scopées par entreprise.
- Montants : DECIMAL (jamais FLOAT). Dates/heures en UTC.
- Pas de suppression physique pour paie, contrats, audit : statut + historique.
- Valeurs datées (`valid_from`, `valid_to`) pour tout ce qui influence la paie.
- Champ `version` pour le verrouillage optimiste.

## Tables globales (hors tenant)
Pays, devises (ISO 4217 + décimales), langues, packs pays, utilisateurs.

## Tables transverses
`outbox_event`, `audit_log` (append-only), `history_*`.

## Modèle détaillé
À produire par module (diagrammes dans `docs/uml/`).
