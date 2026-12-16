# Phase 2 : organisation, employés, contrats

Statut : **livrée** côté backend (modèles, services, API, tests) et interface de base (listes, création, actions de cycle de vie). Aucune règle légale n'est codée (voir §6).

## 1. Objectif et dépendances
Trois apps, du bas niveau vers le haut niveau (vérifié par `core/tests/test_dependencies.py`) :
`tenants -> organization -> employees -> contracts`. `employees` dépend aussi de `accounts` (rattachement d'un compte, périmètres). `attendance`, `payroll` ne sont pas modifiés.

| App | Contenu | Tables |
|---|---|---|
| `organization` | départements en arbre, catalogue des postes | `department`, `job_position` |
| `employees` | dossier employé, données sensibles chiffrées, affectations datées | `employee`, `employee_sensitive`, `assignment` |
| `contracts` | types de contrat (par entreprise), contrats, rémunération datée | `contract_type`, `contract`, `contract_salary` |

Tout modèle hérite de `TenantModel`. Logique dans `services.py`, lectures dans `selectors.py`, vues fines.

## 2. Règles métier implémentées
**Organisation** : code unique par entreprise ; arbre sans cycle (déplacement refusé sous un descendant) ; un département ne se désactive pas s'il a des sous-départements actifs ; parent et établissement d'un autre tenant = introuvables.

**Employés** : cycle `candidate -> hired -> active <-> suspended -> exited` (transitions invalides refusées). Sortie : date obligatoire, jamais avant l'embauche ; l'affectation ouverte est close à cette date. Affectation datée : une seule ouverte par employé (contrainte de base), la précédente est close la veille, l'historique n'est jamais modifié ; responsable ≠ soi-même, **sans boucle hiérarchique**, pas un ancien employé ; département et poste actifs ; département rattaché à un autre établissement refusé. Modification avec contrôle de version (`version_conflict`).

**Contrats** : type fixé par l'entreprise (`is_fixed_term` impose une date de fin) ; essai dans la période ; taux d'activité dans ]0 ; 1] ; devise par défaut = devise de paie de l'entreprise. **Pas de chevauchement** pour un même employé sauf si `company.allow_concurrent_contracts` (verrou sur l'employé, MySQL n'ayant pas de contrainte d'exclusion de plages). Seul un **brouillon** se modifie. **Activation = approbation à quatre yeux** (approbateur ≠ créateur, aussi en base), rémunération renseignée, employé embauché, début ≥ embauche. Rupture : motif obligatoire, la date devient la date de fin, la rémunération en vigueur est close. La rémunération est **datée en ajout seul** (un avenant ajoute une ligne) ; montants en `Decimal` (jamais `float`).

## 3. Permissions et périmètres
| Code | Sensible (2FA) | Rôle |
|---|---|---|
| `organization.department.read/manage`, `organization.position.read/manage` | non | référentiels |
| `employees.employee.read` / `.manage` | non | lecture **à périmètre** / écritures |
| `employees.sensitive.read` / `.manage` | **oui** | identité, coordonnées bancaires (valeurs masquées) |
| `contracts.type.read/manage`, `contracts.contract.read/manage` | non | catalogue, contrats |
| `contracts.contract.approve`, `contracts.salary.read/manage` | **oui** | approbation, rémunération |

**Lecture à périmètre** (`scoped_read`) : un accès limité suffit pour *entrer* dans une vue de lecture, et le selector filtre **dans le SQL** : `company` = tous ; `establishment` = affectation ouverte dans l'établissement ; `department` = dans le département ou ses descendants ; `subordinates` = sa ligne hiérarchique (directs et indirects) et soi-même ; `self` = son dossier (compte rattaché par `link-user`). Hors périmètre ou autre tenant = **404**. Les écritures exigent toujours un droit d'entreprise. Un contrat est visible si son employé l'est.

## 4. API (préfixe `/api/v1`)
| Route | Méthodes | Permission |
|---|---|---|
| `organization/departments/`, `…/{id}/` | GET, POST ; GET, PATCH (déplacer, désactiver) | read / manage |
| `organization/positions/`, `…/{id}/` | idem | read / manage |
| `employees/`, `employees/{id}/` | GET (filtres `status, search, establishment, department, manager`), POST ; GET, PATCH | read (périmètre) / manage |
| `employees/{id}/hire|activate|suspend|exit|link-user/` | POST | manage |
| `employees/{id}/assignments/` | GET (historique), POST | read (périmètre) / manage |
| `employees/{id}/sensitive/` | GET (masqué), PUT | sensitive.read / .manage |
| `contract-types/`, `…/{id}/` | GET, POST ; PATCH | type.read / type.manage |
| `contracts/`, `contracts/{id}/` | GET (filtres `status, employee, contract_type, active_on`), POST ; GET, PATCH (brouillon) | read (périmètre) / manage |
| `contracts/{id}/activate/` | POST | contract.approve |
| `contracts/{id}/suspend|resume|terminate/` | POST | contract.manage |
| `contracts/{id}/salaries/` | GET, POST (avenant) | salary.read / salary.manage |

Erreurs : `{code, message, details, request_id}` (`employees.*`, `contracts.*`, `organization.*`).

## 5. Données sensibles
Numéro d'identité et IBAN : **chiffrés** (Fernet, `core.crypto`), l'empreinte aveugle HMAC (`blind_index`) interdit le même numéro sur deux dossiers sans déchiffrer ; l'API ne renvoie que « renseigné » et les **4 derniers caractères** ; **aucune valeur** (ni montant de salaire) n'entre dans l'outbox donc dans l'audit : seulement les noms de champs (testé).

## 6. Décisions et limites (honnêtes)
- **Aucun type de contrat « légal »** : les packs pays ne contiennent pas de catalogue de types ; le catalogue est propre à l'entreprise. Durées maximales, renouvellements, préavis, période d'essai légale : **non codés**, à ajouter au pack pays avec `source_url` et statut (règle `CLAUDE.md`).
- **Validation par le moteur de workflows (phase 3)** : l'état `in_validation` est réservé ; l'approbation actuelle est un contrôle interne à deux personnes.
- **Sortie d'un employé et contrats** : `employees` ne connaît pas `contracts` (sens des dépendances). La sortie ne rompt pas automatiquement les contrats ouverts : à orchestrer (workflow phase 3 ou tâche).
- **Un contrat actif ne se modifie pas** (hors avenant de rémunération et rupture) : prolongation d'un CDD et avenants de conditions non réalisés.
- **Clé de chiffrement globale provisoire** (politique par entreprise et rotation : décision ouverte de la phase 1). `enc_key_version` est prêt pour la rotation.
- **Pointage** : `attendance` garde `employee_ref` sans clé étrangère ; le rattachement à `employees` (validation de l'identifiant) reste à faire (`employees -> attendance` autorisé par le graphe).
- `membership.department_id` reste un entier sans clé étrangère (évite une dépendance `accounts -> organization`).
- Pas d'import/export, de pièces jointes ni de dossier disciplinaire.
- Frontend : liste, création et actions de cycle de vie livrées (organisation, employés, contrats). Fiche employé détaillée, historique des affectations, avenants de rémunération et type de contrat : à construire.
