# Architecture technique du SIRH international

> Statut : conception (aucun code applicatif). Les règles fiscales et sociales ne sont jamais inventées : elles viennent de packs pays sourcés puis validés.

## 0. Décisions d'architecture (ADR résumés)

| # | Décision | Alternative écartée | Raison |
|---|---|---|---|
| D1 | Monolithe modulaire Django (une base, apps découplées) | Microservices | Équipe réduite, transactions paie/congés/contrats nécessaires, complexité opérationnelle |
| D2 | Multi-tenant : base partagée + `company_id` | Une base par client | Migrations et exploitation simples ; base dédiée possible plus tard par config |
| D3 | Session serveur (cookie HttpOnly, stockée Redis) | JWT dans le navigateur | Révocation immédiate, changement d'entreprise active, pas de token lisible par JS |
| D4 | Navigateur → Nginx → Django `/api/v1` directement (même domaine) | BFF Next.js qui proxifie tout | Moins de couches ; Next.js sert l'UI, Django reste la seule autorité |
| D5 | Moteur de paie : données (taux, barèmes) + calculateur Python par pays | DSL de formules libre | Un DSL est un risque de sécurité et de complexité ; les données sont versionnées, la structure est testée |
| D6 | Biométrie : passerelle d'événements, jamais de gabarits | Stocker les gabarits dans le SIRH | Réduit le risque légal et la surface d'attaque |
| D7 | Outbox transactionnelle pour notifications/audit/cascades | Signaux Django directs | Pas de perte d'événement si Redis tombe |

Changement par rapport à ma première proposition : j'avais évoqué un JWT. Je le remplace par des **sessions serveur** (D3), mieux adaptées à une application web first-party multi-entreprise. Les JWT/OAuth restent pour de futures API publiques.

## 1. Architecture générale

```mermaid
flowchart LR
  U[Navigateur] -->|HTTPS| N[Nginx]
  N -->|/| FE[Next.js]
  N -->|/api/v1| API[Django + DRF]
  FE -.->|appels API même domaine| N
  API --> DB[(MySQL)]
  API --> R[(Redis : sessions, cache, broker)]
  CW[Celery workers] --> DB
  CW --> R
  CB[Celery beat] --> R
  DEV[Pointeuses] -->|push HMAC| GW[Passerelle pointage = endpoint Django dédié]
  GW --> DB
  POLL[Pollers pull] --> DEV
  POLL --> DB
  API -->|fichiers| FS[(Stockage objets : bulletins, exports)]
```

Un seul déploiement Django exécute trois rôles (même code, processus différents) : **api**, **worker**, **beat**.

## 2. Architecture multi-tenant

**Hiérarchie** : `Company` (tenant) → `Establishment` → `Department`. `Company` porte pays, devise, fuseau, langue, pack pays actif.

**Résolution du tenant** (jamais déduite d'un paramètre non vérifié) :

```mermaid
sequenceDiagram
  participant B as Navigateur
  participant M as Middleware
  participant S as Session Redis
  participant DB as MySQL
  B->>M: requête + cookie session + header X-Company-Id
  M->>S: charger user
  M->>DB: Membership(user, company_id) actif ?
  alt membre valide
    M->>M: contextvar current_tenant = company_id
    M->>DB: requêtes filtrées par TenantManager
  else non
    M-->>B: 403
  end
```

Garde-fous en couches (MySQL n'a pas de row-level security, donc tout est applicatif) :
1. `TenantModel` abstrait (champ `company` obligatoire, FK indexée) dont **tous** les modèles métier héritent.
2. `TenantManager` par défaut : sans tenant courant, la requête **lève une erreur** au lieu de tout renvoyer (échec fermé). L'accès hors tenant exige un manager explicite `unscoped`, listé et revu.
3. Index composites `(company_id, …)` ; unicités scopées par tenant.
4. Tâches Celery : `company_id` passé explicitement, contexte reconstruit au démarrage.
5. Clés de cache et chemins de fichiers préfixés par tenant.
6. Test d'architecture CI : tout modèle sans héritage `TenantModel` doit être déclaré dans une liste blanche (référentiels globaux).
7. Tests d'isolation : pour chaque endpoint, un utilisateur du tenant A ne lit/écrit rien du tenant B.

Données globales (hors tenant) : pays, devises, langues, packs pays, utilisateurs, plans d'abonnement.

Évolution : une entreprise très grande peut être routée vers une base dédiée via un routeur de bases Django (`DATABASE_ROUTERS`) sans changer le code métier.

## 3. Architecture backend Django

### 3.1 Applications et dépendances

```mermaid
flowchart TD
  core --> tenants --> accounts
  accounts --> organization --> employees --> contracts
  workflows --> leaves
  contracts --> leaves
  employees --> attendance
  contracts --> payroll
  leaves --> payroll
  attendance --> payroll
  localization --> payroll
  employees --> recruitment
  employees --> training
  notifications
  audit
  reporting
```

Règle : les flèches vont du **bas niveau vers le haut niveau**, pas de cycle. `audit` et `notifications` sont alimentés par l'outbox, aucune app métier ne les importe.

### 3.2 Structure interne d'une app

```
apps/<app>/
  models.py        # données et invariants simples
  services.py      # écritures métier, @transaction.atomic, vérifient les règles
  selectors.py     # lectures complexes, toujours scopées tenant
  permissions.py   # codes de permission de l'app
  serializers.py   # validation d'entrée/sortie
  views.py         # fin : authentifier, autoriser, appeler service/selector
  tasks.py         # Celery, fins, appellent services
  tests/
```

Règles : pas de logique métier dans les vues ni les serializers ; une app n'accède pas aux modèles d'une autre app autrement que par ses `services`/`selectors`.

### 3.3 Transverse
- **Historisation** : `django-simple-history` ou tables d'historique maison sur contrats, salaires, affectations (valeurs datées `valid_from/valid_to` pour tout ce qui impacte la paie).
- **Erreurs** : handler DRF unique, format uniforme `{code, message, details, request_id}`.
- **Concurrence** : champ `version` (verrouillage optimiste) sur les ressources éditées à plusieurs.
- **Idempotence** : en-tête `Idempotency-Key` sur les POST sensibles (lancement de paie, paiement).

## 4. Architecture frontend Next.js

```
frontend/src/
  app/                 # routes (App Router), layouts, groupes (auth) (app) (self-service)
  features/            # un dossier par module métier
    employees/ {api, components, hooks, schemas(zod), types}
    leaves/ payroll/ attendance/ ...
  components/ui/       # shadcn/ui
  lib/ {api-client, auth, i18n, permissions}
  messages/ {fr.json, en.json}
```

- **Client API typé** généré depuis le schéma OpenAPI (drf-spectacular) : une seule source de vérité des types.
- **Cache de données** : TanStack Query (ajout à votre liste, nécessaire en complément de TanStack Table pour le cache et la revalidation).
- **Formulaires** : React Hook Form + Zod (UX uniquement ; le backend valide toujours).
- **Tables** : TanStack Table avec pagination, tri et filtres **côté serveur**.
- **i18n** : `next-intl`, `fr` et `en`, aucun texte en dur ; formats date/nombre/devise selon locale et devise de l'entreprise.
- **Permissions UI** : le backend renvoie la liste des permissions effectives de la session ; l'UI les utilise pour masquer des boutons (confort), jamais comme sécurité.
- Espaces séparés : back-office RH et **self-service employé** (layouts et routes distincts, API distincte `/api/v1/me/...`).

## 5. Communication frontend / backend

- REST versionné `/api/v1/`, JSON, pagination par curseur pour les gros volumes, par page pour les tables administratives.
- Contrat OpenAPI publié et testé en CI (le schéma ne doit pas régresser sans changement de version).
- Même domaine via Nginx : cookies `SameSite=Lax`, pas de CORS ouvert.
- Opérations longues (paie, exports) : `202 Accepted` + ressource `job` interrogeable (`GET /jobs/{id}`), plus tard SSE/WebSocket pour la progression.
- Erreurs : codes HTTP corrects, `code` métier stable traduisible côté frontend.

## 6. Sessions et authentification

```mermaid
sequenceDiagram
  participant B as Navigateur
  participant A as API
  participant R as Redis
  B->>A: POST /auth/login (email, mot de passe)
  A->>A: vérifie (Argon2), limite de débit
  alt 2FA requis
    A-->>B: 202 challenge
    B->>A: POST /auth/2fa (TOTP)
  end
  A->>R: crée session (user, memberships, expire)
  A-->>B: Set-Cookie sessionid HttpOnly Secure SameSite=Lax + csrftoken
  B->>A: requêtes + cookie + X-CSRFToken + X-Company-Id
```

- Mots de passe Argon2 ; verrouillage progressif et limitation de débit (par IP et par compte).
- 2FA TOTP obligatoire pour les rôles sensibles (paie, admin) ; codes de secours.
- Session : durée glissante courte, expiration absolue, révocation par l'utilisateur et l'administrateur, liste des sessions actives.
- Modèle d'identité : `User` ↔ `Membership(user, company, rôle, périmètre)` : un utilisateur (ex. cabinet comptable) peut accéder à plusieurs entreprises, une seule active par requête.
- SSO (OIDC/SAML) : prévu par le modèle (`identity_provider` par entreprise), non réalisé au départ.

## 7. Permissions

Trois couches, **évaluées côté serveur par un service unique** `PermissionService` :

1. **RBAC** : un rôle = ensemble de codes `module.ressource.action` (ex. `payroll.run.approve`). Rôles système + rôles personnalisés par entreprise.
2. **Périmètre** (scope) de l'affectation : `company`, `establishment`, `department`, `subordinates`, `self`.
3. **Objet et champ** : un manager voit son équipe ; le salaire n'est visible qu'avec `employee.salary.read`.

```mermaid
flowchart LR
  R[Requête] --> A{Authentifié ?}
  A -- non --> X1[401]
  A -- oui --> T{Membership dans ce tenant ?}
  T -- non --> X2[403]
  T -- oui --> P{Permission du rôle ?}
  P -- non --> X3[403]
  P -- oui --> S{Objet dans le périmètre ?}
  S -- non --> X4[404]
  S -- oui --> F[Filtrage des champs] --> OK[Réponse]
```

- Refus par défaut ; chaque vue déclare sa permission (test CI : une vue sans permission déclarée échoue).
- Les **selectors** appliquent le périmètre dans la requête SQL, pas en filtrant après coup.
- Règles de séparation des tâches (ex. celui qui saisit une paie ne l'approuve pas).
- Matrice de permissions testée automatiquement (rôle × endpoint × résultat attendu).

## 8. Traitements asynchrones

```mermaid
flowchart LR
  API[API / service] -->|même transaction| OB[(Outbox)]
  OB --> REL[Relais outbox, beat] --> Q[(Redis broker)]
  Q --> Wd[worker default]
  Q --> Wp[worker payroll]
  Q --> Wa[worker attendance]
  Q --> Wn[worker notifications]
  Q --> Wr[worker reports]
  BEAT[Celery beat] --> Q
```

- Files séparées par charge : `payroll` (lourd, concurrence limitée), `attendance` (volume), `notifications`, `reports`, `default`.
- **Fiabilité** : l'événement est écrit dans la table outbox dans la **même transaction** que la donnée ; un relais le publie. Redis peut tomber sans perte.
- Tâches **idempotentes** (rejouables sans effet double), `acks_late`, retries avec backoff, file des échecs (dead letter) visible.
- Contexte tenant explicite dans chaque message ; jamais de requête sans `company_id`.
- Redis avec persistance AOF ; les **résultats importants vivent en base**, pas dans le backend de résultats Celery.
- Planifié (beat) : relances d'escalade de workflow, clôtures de période, import de pointages (pull), purge/retention RGPD.

## 9. Connecteurs biométriques

```mermaid
flowchart TD
  subgraph Terminaux
    D1[Pointeuse A]
    D2[Pointeuse B]
  end
  D1 -->|push signé HMAC| EP[Endpoint ingestion]
  D2 -.->|pull périodique| PL[Poller Celery]
  EP --> RAW[(RawPunch : append-only)]
  PL --> RAW
  RAW --> N[Normalisation par adaptateur]
  N --> EV[(AttendanceEvent)]
  EV --> C[Calcul des présences / anomalies]
  C --> PAY[Données pour la paie]
```

- **Interface `DeviceAdapter`** (une implémentation par marque/protocole) : `fetch_punches()`, `parse(payload)`, `health()`. Ajouter une marque = ajouter un adaptateur, sans toucher au reste.
- **Registre des terminaux** : appartient à un établissement, secret/clé propre, fuseau, dernière synchronisation, statut.
- **RawPunch** (journal brut immuable) puis **AttendanceEvent** normalisé : permet de rejouer une normalisation corrigée.
- **Déduplication** : clé `(terminal, id_utilisateur_terminal, horodatage, sens)`.
- **Correspondance** `id_terminal ↔ employé` explicite (les terminaux ont leurs propres identifiants).
- Horloges : conservation de l'heure du terminal, de l'heure de réception, et de l'écart ; conversion en UTC, affichage au fuseau de l'établissement.
- Pannes : les terminaux bufferisent hors ligne ; l'ingestion accepte des événements en retard et hors ordre.
- Méthode de vérification enregistrée (`fingerprint|face|card|pin|manual`) ; les corrections manuelles sont tracées et soumises à workflow.
- **Aucun gabarit biométrique n'est stocké ni transité par le SIRH.** Consentement et base légale gérés comme données RH, à faire valider juridiquement par pays.

## 10. Moteur de paie

### 10.1 Cycle de vie

```mermaid
stateDiagram-v2
  [*] --> Brouillon
  Brouillon --> Calcule: calcul (async)
  Calcule --> Brouillon: recalcul
  Calcule --> EnVerification
  EnVerification --> Approuve: workflow de validation
  EnVerification --> Brouillon: rejet
  Approuve --> Clos: clôture (verrouillage)
  Clos --> [*]
  note right of Clos: immuable ; correction = régularisation sur période suivante
```

### 10.2 Pipeline de calcul

```mermaid
flowchart LR
  A[PayrollRun période, établissement] --> B[Figer les entrées<br/>contrat, présences, congés, éléments variables]
  B --> C[Résoudre le pack pays<br/>version valide à la date de période]
  C --> D[Calculateur du pays]
  D --> E[Lignes de bulletin<br/>gains, cotisations, impôts, net]
  E --> F[Contrôles de cohérence]
  F --> G[Verrouillage + écritures comptables]
  G --> H[Bulletins PDF async]
```

Principes :
- **Calcul par employé** en tâches parallèles (chord Celery), résultat agrégé ; reprise possible si une tâche échoue.
- **Reproductibilité** : le run stocke la **version du pack** et un **instantané des entrées** ; recalculer plus tard donne le même résultat.
- **`Decimal` partout**, jamais `float` ; règles d'arrondi (par ligne ou sur total, nombre de décimales de la devise) définies par pack.
- **Données** (taux, barèmes, plafonds avec `valid_from/valid_to` et source) séparées du **code** (ordre de calcul et cas particuliers du pays, classe `Calculator` testée).
- Pas de `eval` ni de formules libres saisies par l'utilisateur. Si une configuration par client est nécessaire (primes), elle utilise un jeu limité de types d'éléments (montant fixe, pourcentage d'une base, par heure…).
- **Simulation** (dry-run) sans écriture comptable ni verrouillage.
- **Traçabilité financière** : chaque ligne référence sa règle source ; journal d'audit immuable des approbations ; pas de suppression physique.
- Un pack n'est utilisable en production que si `payroll_status = validated`.
- Multi-devise : devise de paie de l'entreprise, taux de change datés et sourcés si conversion.

## 11. Workflows configurables

Modèle :
- `WorkflowDefinition` (versionnée, par type de demande : congé, correction de pointage, contrat, paie…) → `Step` ordonnées avec conditions.
- `WorkflowInstance` rattachée à un objet cible (référence générique) et à la **version** de la définition au moment du lancement (une modification de définition n'affecte pas les demandes en cours).
- `Task` : tâche d'approbation assignée.

```mermaid
stateDiagram-v2
  [*] --> EnCours
  EnCours --> EnCours: étape approuvée, étape suivante
  EnCours --> Approuve: dernière étape approuvée
  EnCours --> Rejete: rejet
  EnCours --> Annule: annulation par le demandeur
  Approuve --> [*]
  Rejete --> [*]
  Annule --> [*]
```

- **Résolution des approbateurs** : rôle, responsable hiérarchique N+1/N+2, chef de département, utilisateur précis ; délégation pendant une absence.
- **Conditions** simples et déclaratives (ex. durée > X jours) : pas de code libre.
- **Effet de fin** : la définition référence un *handler* enregistré dans le code (ex. congé approuvé → débiter le solde, dans une transaction), pas du code saisi.
- L'escalade et la délégation sont des états de la **tâche**, pas de l'instance (voir `uml/05-etats.md` §4). Escalade et rappels par beat ; chaque transition journalisée dans l'audit.
- Le moteur ne connaît pas les modules métier : ceux-ci s'enregistrent (inversion de dépendance), ce qui évite le cycle `workflows ↔ leaves`.

## 12. Risques

### Complexité
| Risque | Mitigation |
|---|---|
| Périmètre énorme (15 modules, 61 pays) | Phasage strict, Core HR d'abord, un pays de paie à la fois |
| Moteur de workflow trop générique | Conditions et handlers limités ; commencer par 2 types de demande |
| Couplage entre apps | Règles d'import vérifiées en CI (`import-linter`) |
| Moteur de paie qui devient un DSL | Données + calculateurs Python testés, pas de formules libres |
| Dérive des packs pays | Statuts `draft/sourced/validated`, source obligatoire, tests par pack |

### Performance
| Risque | Mitigation |
|---|---|
| Calcul de paie de milliers d'employés | Parallélisme par employé, file dédiée, index composites `(company_id, …)`, pas de N+1 |
| Ingestion de pointages (volume) | Écriture en lot, déduplication par clé unique, partitionnement par mois si besoin |
| Listes et rapports lourds | Pagination serveur, vues/tables de synthèse, rapports en asynchrone |
| « Voisin bruyant » entre tenants | Quotas, files séparées, limitation de débit par tenant |
| Évaluation des permissions coûteuse | Cache de la matrice par session, invalidation sur changement de rôle |

### Sécurité
| Risque | Mitigation |
|---|---|
| Fuite inter-tenants (le plus grave) | Manager en échec fermé, tests d'isolation systématiques, CI |
| Élévation de privilèges / IDOR | Périmètre dans le SQL, 404 hors périmètre, tests matriciels |
| Données sensibles (salaire, IBAN, identité) | Chiffrement des champs sensibles, masquage par défaut, accès journalisé |
| Falsification de pointage | Signature HMAC des terminaux, journal brut immuable, corrections tracées |
| Fraude interne en paie | Séparation des tâches, double approbation, audit immuable, verrouillage |
| Vol de session | Cookie HttpOnly/Secure, CSRF, 2FA, révocation, rotation |
| Secrets et clés | Gestion hors dépôt (variables d'environnement/coffre), rotation des clés de chiffrement |
| Conformité (RGPD et lois locales) | Registre des traitements, rétention et purge, export/effacement, avis juridique par pays |
| Panne Redis | AOF + outbox en base : pas de perte de données métier |

## 13. Points à valider avant la phase 1

1. Accord pour ajouter **TanStack Query** à la stack.
2. Politique de **chiffrement des champs** (clé par tenant ou clé globale) : impact sur la recherche et les exports.
3. Stockage des fichiers (bulletins, pièces) : disque, S3 compatible ou autre.
4. Politique de **rétention** des données de pointage et de paie par pays (à faire valider juridiquement).
5. Premier modèle de terminal de pointage, pour écrire le premier adaptateur.
