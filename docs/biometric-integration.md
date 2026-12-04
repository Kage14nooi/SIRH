# Intégration biométrique et pointage

Statut : **noyau livré et testé** (connecteurs, équipements, authentification, ingestion, fuseaux, déduplication, présences, anomalies, corrections tracées, synchronisation, rétention, politique de confidentialité). **Aucun protocole de fabricant réel n'est implémenté** : seuls deux connecteurs de référence neutres existent (voir §6 et §11). Aucun avis juridique n'est donné ici : voir `docs/biometric-privacy.md`.

## 1. Principe directeur : identifiants et événements, jamais de biométrie
Le rapprochement biométrique (empreinte, visage, paume…) a lieu **sur le terminal**. Le SIRH ne reçoit que : l'identifiant de l'utilisateur *dans le terminal*, l'heure, le sens et le **libellé** du moyen utilisé (`fingerprint`, `card`…). Quatre protections indépendantes empêchent qu'une donnée biométrique n'entre :
1. **Garde de charge utile** (`engine/sanitizer.py`, indépendante du fabricant) : tout champ nommé *template, image, photo, minutiae, embedding…*, toute valeur de plus de 256 caractères ou binaire ⇒ le lot **entier** est refusé (422), rien n'est stocké, seuls les *noms* de champs sont journalisés.
2. **Projection sur liste blanche** : le journal brut ne conserve que `user_id, timestamp, direction, method, event_id`, jamais le message d'origine.
3. **Modèle de données** : aucun champ capable de porter un gabarit ; un test d'architecture (`test_no_model_can_store_raw_biometric_data`) échoue sinon, avec une liste blanche stricte des seuls champs de *gouvernance* (booléens, références, libellés).
4. **Politique par établissement** : la biométrie est **désactivée par défaut** ; l'activer exige de référencer la base légale **et** l'analyse d'impact (contrainte de base, pas seulement du code).

## 2. Architecture

```mermaid
flowchart LR
  subgraph Terrain
    T1[Terminal A\n(match on device)]
    T2[Terminal B]
    GW[Passerelle / API fabricant]
  end
  T1 -->|POST signé HMAC| ING[/attendance/ingest/]
  T2 -->|POST signé HMAC| ING
  POLL[Celery beat : sync_pull_devices] -->|GET + jeton, garde SSRF| GW
  subgraph SIRH [SIRH : apps/attendance]
    ING --> AUTH[device_auth : signature, fenêtre, nonce, quota]
    POLL --> SYNC[sync : curseur, retard exponentiel]
    AUTH --> SAN[engine.sanitizer : refus biométrique]
    SYNC --> SAN
    SAN --> CON[connectors.registry : parse() par fabricant]
    CON --> NORM[engine.timezones : UTC + drapeaux]
    NORM --> DED[déduplication : clé unique]
    DED --> POL[privacy : politique + consentements]
    POL --> EVT[(AttendanceEvent immuable)]
    SAN -.rejet.-> ANO[(AttendanceAnomaly)]
    POL -.violation.-> ANO
    EVT --> PRES[engine.presence : paires entrée/sortie]
    PRES --> DAY[(DailyAttendance dérivée)]
    PRES --> ANO
    COR[Corrections : demande → décision ≠ demandeur] --> EVT
  end
  DAY --> PAY[Paie, phase 5 : entrées prévues]
```

Dépendances (vérifiées par `test_dependencies.py`) : `attendance` n'importe que `core` et `tenants` ; `engine/` et `connectors/` sont des **noyaux purs** (ni Django ni base), importés par `attendance` seulement.

## 3. Séquence d'ingestion (push)

```mermaid
sequenceDiagram
  participant T as Terminal
  participant V as DeviceIngestView
  participant A as device_auth
  participant S as sanitizer
  participant C as Connecteur
  participant I as ingestion
  participant DB as Base
  T->>V: POST corps JSON + X-Device-Id, X-Timestamp, X-Nonce, X-Signature
  V->>A: authenticate(corps brut)
  alt signature, fenêtre ±300 s, nonce neuf, équipement actif
    A-->>V: équipement (donc entreprise)
  else n'importe quel échec
    A-->>T: 401 identique (aucune indication)
  end
  V->>S: find_violations(charge)
  alt donnée biométrique ou valeur anormale
    S-->>T: 422, lot refusé, anomalie (noms de champs seulement)
  end
  V->>C: parse(charge) -> NormalizedPunch[]
  V->>I: ingest_parsed (une transaction)
  loop chaque pointage
    I->>I: heure -> UTC (drapeaux DST), futur ? tardif ? dérive ?
    I->>I: identifiant -> salarié, politique, consentement
    I->>DB: brut + événement (point de sauvegarde ; doublon = brut « duplicate »)
  end
  I->>DB: recalcul des (salarié, jour) touchés
  I-->>T: 200 {received, accepted, duplicates, rejected, server_time}
```

## 4. Modèle de données (apps/attendance/models.py)

```mermaid
erDiagram
  Establishment ||--o{ Device : "associé à"
  Device ||--o{ DeviceUserMapping : "identifiant terminal -> salarié"
  Device ||--o{ RawPunch : "journal brut, ajout seul"
  RawPunch ||--o| AttendanceEvent : "origine"
  Establishment ||--|| AttendancePolicy : "politique"
  Establishment ||--o{ AttendanceEvent : "fuseau, politique"
  AttendanceEvent }o--o| AttendanceCorrection : "annulé par"
  AttendanceCorrection }o--o| AttendanceEvent : "cible / résultat"
  AttendanceEvent }o..o{ DailyAttendance : "calcule (dérivé)"
  Device ||--o{ AttendanceAnomaly : "signale"
  BiometricConsent }o--|| AttendancePolicy : "exigé par"
```

| Modèle | Rôle | Garanties |
|---|---|---|
| `Device` | équipement : fabricant, modèle, série, mode push/pull, fuseau, config non secrète, secrets chiffrés, suivi (dernier signe de vie, échecs, dérive) | série unique par entreprise ; secrets jamais renvoyés par l'API |
| `DeviceUserMapping` | identifiant du terminal ↔ salarié, **explicite** | unique par terminal ; pas de remplacement silencieux |
| `RawPunch` | journal brut projeté sur liste blanche, avec statut (`accepted/duplicate/rejected`) et motif | ajout seul : ORM **et** trigger MySQL |
| `AttendanceEvent` | pointage normalisé (UTC, sens, moyen, drapeaux, dérive mesurée) | faits immuables ; seules transitions : salarié NULL→valeur, annulation NULL→correction ; clé de déduplication unique |
| `AttendancePolicy` | par établissement : coupure du jour, seuils techniques, biométrie (indicateurs et références), rétention | biométrie ⇒ références obligatoires (CHECK) |
| `BiometricConsent` | consentement par salarié et moyen, avec référence du justificatif | retrait non rétroactif |
| `AttendanceCorrection` | ajout ou annulation, motif, demandeur, décideur, résultat | décideur ≠ demandeur (CHECK) ; figée une fois décidée (ORM + trigger) |
| `AttendanceAnomaly` | écart détecté, dédoublonné par signature | une anomalie traitée n'est pas rouverte |
| `DailyAttendance` | présence calculée d'un salarié un jour | **dérivée** : recalculable à tout moment |

## 5. Authentification des équipements
Chaque équipement a **son propre secret** (≥ 256 bits, montré une seule fois à la création ou à la rotation, stocké chiffré). Requête signée : `HMAC-SHA256(secret, "<timestamp>.<nonce>." + corps)`.
- Fenêtre d'horloge ±300 s, `nonce` à usage unique (consommé *après* une signature valide : un tiers ne peut pas « brûler » le nonce d'un autre).
- Toute défaillance (équipement inconnu, désactivé, signature fausse, horloge, nonce, en-têtes absents, signature non ASCII) renvoie **la même réponse 401** ; le calcul de signature est toujours effectué (pas de différence de temps).
- Rotation : l'ancien secret reste valable 24 h (configurable) ; un équipement retiré ne s'authentifie plus jamais.
- Le **tenant vient de l'équipement**, jamais d'un en-tête fourni par l'appelant (testé : un `X-Company-Id` d'une autre entreprise est ignoré).
- Quota par équipement (120 req/min par défaut) appliqué *après* authentification ; limitation par IP avant (Nginx + DRF).

## 6. Connecteurs indépendants des fabricants
Un connecteur (`connectors/base.py`) déclare `vendor`, `models`, `supports_push/pull`, `config_keys` et implémente `parse(payload) -> ParsedBatch` (et `fetch(...)` pour le pull). Il est **pur** : il reçoit des données, rend des données ; l'authentification, la déduplication, les fuseaux, la politique et les présences lui sont étrangers.
- `generic_json` : protocole de **référence** neutre (spécifié dans le docstring du module), push.
- `generic_http_pull` : interrogation HTTP de référence (`GET {base_url}/punches?since=`), jeton Bearer, curseur ; **garde SSRF** : aucune adresse n'est contactée par défaut ; il faut lister les plages autorisées (`ATTENDANCE_PULL_ALLOWED_CIDRS`), et boucle locale, lien local et métadonnées cloud restent interdits même si la plage les contient (limite connue : fenêtre de « DNS rebinding », préférer des IP et un segment réseau isolé).
- **Ajouter une marque** : écrire une classe `Connector`, l'enregistrer dans `connectors/__init__.py`, ajouter ses tests de `parse`. Rien d'autre ne change. **Ne pas inventer** un protocole : l'écrire avec la documentation du fabricant et du matériel réel (décision ouverte §11).

## 7. Normalisation, fuseaux, déduplication
- **Tout est stocké en UTC** ; affiché dans le fuseau (équipement > établissement > entreprise).
- Heure locale **inexistante** (passage à l'heure d'été) ⇒ décalée par la base de fuseaux et marquée `nonexistent_local_time` ; heure **ambiguë** (retour à l'heure d'hiver) ⇒ première occurrence, marquée `ambiguous_local_time`. Jamais en silence.
- **Dérive d'horloge** : mesurée (`device_now` vs réception), conservée, signalée au-delà de la tolérance ; les heures ne sont **jamais corrigées automatiquement**.
- **Événement futur** (> tolérance) : refusé. **Événement tardif** (terminal resté hors ligne) : accepté, marqué `late`, une alerte par terminal et par jour.
- **Déduplication** : clé `(équipement, identifiant terminal, instant UTC, sens)` unique en base ; le moyen de vérification n'en fait pas partie. Un lot rejoué n'ajoute rien ; la concurrence est réglée par la contrainte, pas par une vérification préalable.
- Le lot est **atomique** : une panne en cours de route annule tout ; le terminal rejoue, sans perte ni doublon.

## 8. Calcul des présences et anomalies
`engine/presence.py` (pur, déterministe) apparie entrée/sortie pour un salarié et un jour de travail (heure locale moins la coupure de la politique). Rebonds (même sens sous `min_gap`) ignorés ; sens inconnu alterné **et marqué** si la politique l'autorise ; une entrée sans sortie n'est **jamais comptée** (aucune sortie devinée). Anomalies : `missing_out, orphan_out, double_in, unknown_direction, long_shift`, auxquelles s'ajoutent à l'ingestion `unmapped_user, clock_skew, late_event, future_event, *_local_time, biometric_*`, et à l'exploitation `device_silent, sync_failed`. Un recalcul **résout automatiquement** les anomalies qui ne s'appliquent plus (ex. sortie ajoutée par correction).
Service de nuit : choisir une coupure en milieu de journée (ex. 12:00), sinon arrivée et départ tombent sur deux jours (testé). Aucun seuil légal n'est codé : `min_gap`, `max_shift` etc. sont des paramètres **techniques**.

## 9. Corrections manuelles tracées
Jamais d'édition en place. `add_event` (pointage manuel, moyen `manual`) ou `void_event` (annulation, l'original reste en base) : une **demande** (permission `correction.request`), une **décision par une autre personne** (`correction.approve` + contrôle de personne en service **et** en base), un **effet** qui recalcule la présence. Le demandeur, le décideur, les dates, les motifs et l'événement résultant restent consultables ; chaque étape va dans l'outbox puis l'audit. (À terme, l'approbation passera par le moteur de workflows de la phase 3.)

```mermaid
stateDiagram-v2
  [*] --> pending: demande (motif obligatoire)
  pending --> approved: décideur ≠ demandeur
  pending --> rejected: décideur ≠ demandeur
  approved --> [*]: pointage ajouté ou annulé, présence recalculée
  rejected --> [*]: aucun effet
```

## 10. API (`/api/v1/attendance`)
| Méthode | Route | Permission |
|---|---|---|
| POST | `ingest/` | signature d'équipement (aucune session) |
| GET | `connectors/` | `device.read` |
| GET / POST | `devices/` | `device.read` / `device.manage` (POST : secret montré une fois) |
| GET / PATCH | `devices/{id}/` | `device.read` / `device.manage` |
| POST | `devices/{id}/activate|disable|retire|rotate-secret|sync/` | `device.manage` |
| GET / POST | `devices/{id}/mappings/` ; DELETE `…/{mapping}/` | `device.read` / `device.manage` |
| GET | `events/`, `presence/` (filtres, tri, pagination) | `event.read`, `presence.read` |
| GET | `anomalies/` ; POST `anomalies/{id}/resolve/` | `anomaly.read` ; `anomaly.resolve` |
| GET / POST | `corrections/` ; POST `…/{id}/approve|reject/` | `event.read` / `correction.request` ; `correction.approve` |
| GET / PUT | `policies/{establishment}/` | `device.read` / `policy.manage` |
| GET / POST | `consents/` ; POST `…/{id}/withdraw/` | `consent.manage` |

Les permissions *sensibles* (`device.manage, event.read, presence.read, correction.approve, policy.manage, consent.manage`) exigent la 2FA quand la politique est active. Isolation : tout est filtré par entreprise (404 hors tenant, testé sur chaque route).

## 11. Écarts, limites et décisions ouvertes (honnêtes)
- **Aucun fabricant réel** : les connecteurs livrés sont neutres. Le choix du premier modèle (point §13.5 de `architecture.md`) reste à faire ; l'écrire exige la documentation et du matériel.
- **Secret en base chiffré (clé globale provisoire)**, pas en coffre (`secret_ref` du SQL initial) : la vérification HMAC exige le secret côté serveur. À reprendre avec la politique de clés (rotation, coffre).
- **`employee_ref` sans clé étrangère** et **correspondances non datées** (pas de `valid_from/valid_to`) en attendant le module Employés ; réaffecter un identifiant de terminal impose de supprimer puis recréer l'association (l'historique reste attaché à l'ancien salarié).
- **Pas de planning** : retards, absences et heures supplémentaires exigent horaires et contrats (phases 2 à 4). La présence calculée ne donne que le temps pointé.
- **Corrections** : double étape interne, pas encore le moteur de workflows ; **pas d'appartenance à un périmètre** (un salarié pointant dans deux établissements prend la politique du premier pointage du jour).
- **Pull** : fenêtre de DNS rebinding résiduelle ; interrogation séquentielle (suffisante pour quelques dizaines de terminaux).
- **Droits des personnes** (accès, effacement) et **purge des données d'un salarié** à sa demande : non réalisés (la rétention automatique l'est) ; conflit à arbitrer avec les durées légales de conservation de la paie.
- **MySQL** : intégrité par triggers (journal brut, faits d'un événement, corrections décidées) ; pas de trigger `DELETE` car la purge de rétention doit pouvoir supprimer.
- Le schéma `08_attendance.sql` est annoté de ses écarts avec l'implémentation.
