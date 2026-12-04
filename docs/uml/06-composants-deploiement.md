# 06 : Diagrammes de composants et de déploiement

PlantUML (Mermaid n'a pas de diagramme de composants/déploiement UML).

## 1. Diagramme de composants

**Acteurs externes** : navigateur utilisateur, terminaux de pointage, serveur SMTP, stockage objets. **Responsabilité** : montrer les composants logiques, leurs interfaces et le sens des dépendances.

```plantuml
@startuml
skinparam componentStyle uml2
actor "Utilisateur" as U
node "Terminal pointage" as TP
cloud "SMTP" as SMTP
database "Stockage objets" as OBJ

package "Frontend (Next.js)" {
  [UI Back-office RH] as FE1
  [UI Self-service] as FE2
  [Client API généré\n(OpenAPI)] as CL
}

package "Backend Django" {
  package "Noyau" {
    [core] as core
    [tenants] as tenants
    [accounts] as accounts
    [audit] as audit
  }
  package "Métier" {
    [organization] as org
    [employees] as emp
    [contracts] as con
    [leaves] as lea
    [attendance] as att
    [payroll] as pay
    [recruitment] as rec
    [training] as tra
  }
  package "Moteurs et services" {
    [workflows] as wf
    [localization\n(packs pays)] as loc
    [notifications] as notif
    [reporting] as rep
    [device_gateway\n(adaptateurs)] as gw
  }
  interface "API REST /api/v1" as API
  interface "Ingestion /device" as ING
}

database "MySQL" as DB
queue "Redis\n(sessions, cache, broker)" as RED
component "Celery workers + beat" as CEL

U --> FE1
U --> FE2
FE1 --> CL
FE2 --> CL
CL --> API
TP --> ING
API - accounts
ING - gw

emp ..> org
con ..> emp
lea ..> emp
lea ..> wf : handler enregistré
att ..> emp
gw ..> att
pay ..> con
pay ..> lea
pay ..> att
pay ..> loc
pay ..> wf : handler enregistré
rec ..> emp
tra ..> emp
org ..> tenants
emp ..> tenants
tenants ..> core
accounts ..> tenants
notif ..> core
audit ..> core
rep ..> emp
rep ..> pay

core --> DB
CEL --> DB
CEL --> RED
accounts --> RED
CEL ..> pay
CEL ..> gw
CEL ..> notif
notif --> SMTP
pay --> OBJ : bulletins PDF
rep --> OBJ : exports
@enduml
```

**Relations et règles** :
- Les dépendances vont du métier vers le noyau, **jamais l'inverse** ; `workflows` ne dépend d'aucun module métier (ce sont `leaves`, `pay`… qui enregistrent leurs handlers).
- `audit` et `notifications` sont alimentés par l'outbox ; les modules métier ne les importent pas (ils n'apparaissent donc pas comme dépendances métier).
- `payroll` est le plus dépendant (contrats, congés, présences, packs) : il se construit en dernier (phase 5).
- Le frontend ne parle qu'à l'API (client généré) ; `Self-service` utilise `/api/v1/me/...`.
- Vérifiable en CI avec `import-linter` (contrats d'import).

**Cohérence** : les composants correspondent 1 pour 1 aux apps Django de `architecture.md` §3 et aux classes de `02-classes.md` (chaque classe appartient à un composant : `RawPunch` → attendance/gateway, `CountryPack` → localization, `WorkflowInstance` → workflows…).

## 2. Diagramme de déploiement

**Responsabilité** : topologie d'exécution. La cible initiale est **une machine Docker Compose** (développement, démonstration, premiers clients) ; la cible de croissance sépare les rôles sur plusieurs nœuds. L'hébergeur n'est pas fixé (décision ouverte).

```plantuml
@startuml
node "Poste client" as C {
  artifact "Navigateur" as BR
}
node "Site client (par établissement)" as S {
  artifact "Terminal pointage\n(empreinte/visage)" as TERM
}
node "Hôte applicatif (Docker)" as H {
  node "Conteneur nginx" as N
  node "Conteneur frontend\n(Next.js)" as F
  node "Conteneur api\n(Django + Gunicorn)" as A
  node "Conteneur worker\n(Celery)" as W
  node "Conteneur beat\n(Celery beat)" as B
}
node "Hôte données" as D {
  database "MySQL 8.4\n(volume persistant)" as M
  queue "Redis 7\n(AOF)" as R
}
node "Stockage objets" as O {
  artifact "Bulletins PDF, exports" as OB
}
node "GitLab" as G {
  artifact "CI/CD, registre d'images" as CI
}
cloud "SMTP" as SM

BR --> N : HTTPS 443
TERM --> N : HTTPS (HMAC)
N --> F : HTTP 3000
N --> A : HTTP 8000
A --> M : TCP 3306
A --> R : TCP 6379
W --> M
W --> R
B --> R
A --> OB
W --> OB
W --> SM
CI ..> H : déploiement
@enduml
```

**Relations / responsabilités** :
- `nginx` = seul point d'entrée exposé : TLS, routage `/` → frontend, `/api` → backend, limitation de débit ; les autres nœuds ne sont pas exposés.
- `api`, `worker`, `beat` = **la même image** avec des commandes différentes ; `beat` doit être **unique** (un seul planificateur).
- `worker` se décline en pools par file (`payroll`, `attendance`, `notifications`, `reports`) pour la montée en charge.
- MySQL et Redis sur un réseau privé, volumes persistants et sauvegardés (MySQL : sauvegardes chiffrées + test de restauration ; Redis : AOF).
- Les terminaux envoient en HTTPS vers `/device` ; pour des terminaux qui ne savent pas faire de HTTPS, une **passerelle locale** sur site (pull) est à prévoir : à confirmer selon le matériel choisi.

**Cohérence** : en phase 0, `docker-compose.yml` ne déploie que `mysql`, `redis`, `nginx` ; les conteneurs `frontend`, `api`, `worker`, `beat` s'ajoutent avec le code. Aucun secret dans les images : variables d'environnement/coffre.

## Vérification de cohérence globale du dossier `uml/`

| Élément | Défini dans | Utilisé dans |
|---|---|---|
| Acteurs AP, EX, AE, RH, GP, VP, MG, EM, TP, AU | 01 | 03, 04, 06 |
| Classes et attributs | 02 | 03 (participants/tables), 05 (`status`) |
| Statuts | 05 | 02, 03, 04 |
| Composants = apps Django | 06 | `architecture.md` §3 |
| Outbox → audit/notifications | 02 (vue 5) | 03, 06 |
| Pack pays `validated` requis pour paie | 05 §7 | 03 (diag. 6), 04 (diag. 3 et 5) |

**Points ouverts transverses** (à trancher, impactent plusieurs diagrammes) : contrats simultanés (`allow_concurrent_contracts`), clés primaires BIGINT vs UUID, premier modèle de terminal (adaptateur/passerelle locale), hébergeur et stockage objets, clé de chiffrement (par tenant ou globale).
