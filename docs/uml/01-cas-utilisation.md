# 01 : Diagrammes de cas d'utilisation

Mermaid ne gère pas les cas d'utilisation UML : tout ce fichier est en **PlantUML** (rendu avec l'extension VS Code « PlantUML » ou plantuml.com).

## Acteurs (communs à tous les diagrammes du dossier `uml/`)

| Code | Acteur | Rôle |
|---|---|---|
| AP | Administrateur plateforme | Équipe éditeur : crée les entreprises, gère abonnements et référentiels globaux |
| EX | Expert pays | Source et valide les packs pays (légal/paie) |
| AE | Administrateur entreprise | Configure l'entreprise, utilisateurs, rôles, workflows |
| RH | Responsable RH | Gère employés, contrats, congés, recrutement, formation |
| GP | Gestionnaire de paie | Prépare, calcule, soumet la paie |
| VP | Validateur de paie | Approuve la paie (distinct de GP : séparation des tâches) |
| MG | Manager | Valide les demandes de son équipe, consulte ses subordonnés |
| EM | Employé | Self-service limité |
| TP | Terminal de pointage | Système externe, envoie les pointages |
| AU | Auditeur | Lecture seule du journal d'audit et des rapports |

Relations UML utilisées : association acteur→cas, `<<include>>` (sous-cas obligatoire), `<<extend>>` (comportement optionnel), généralisation (VP est une spécialisation de rôle approuveur, pas de GP).

## 1. Diagramme global

```plantuml
@startuml
left to right direction
skinparam packageStyle rectangle
actor "Admin plateforme" as AP
actor "Expert pays" as EX
actor "Admin entreprise" as AE
actor "Responsable RH" as RH
actor "Gestionnaire paie" as GP
actor "Validateur paie" as VP
actor "Manager" as MG
actor "Employé" as EM
actor "Terminal pointage" as TP
actor "Auditeur" as AU

rectangle "SIRH international" {
  package "Plateforme" {
    usecase "Gérer entreprises\n(tenants)" as P1
    usecase "Gérer packs pays" as P2
  }
  package "Administration entreprise" {
    usecase "Configurer entreprise\net établissements" as A1
    usecase "Gérer utilisateurs,\nrôles, permissions" as A2
    usecase "Configurer workflows" as A3
  }
  package "Cœur RH" {
    usecase "Gérer organisation" as H1
    usecase "Gérer employés" as H2
    usecase "Gérer contrats" as H3
    usecase "Gérer congés" as H4
    usecase "Gérer recrutement" as H5
    usecase "Gérer formation" as H6
  }
  package "Temps et paie" {
    usecase "Importer pointages" as T1
    usecase "Consulter/corriger présences" as T2
    usecase "Gérer la paie" as T3
    usecase "Approuver la paie" as T4
  }
  package "Transverse" {
    usecase "Valider une demande\n(workflow)" as X1
    usecase "Consulter tableaux\nde bord et rapports" as X2
    usecase "Consulter audit" as X3
    usecase "Recevoir notifications" as X4
    usecase "Self-service employé" as X5
  }
}
AP --> P1
AP --> P2
EX --> P2
AE --> A1
AE --> A2
AE --> A3
RH --> H1
RH --> H2
RH --> H3
RH --> H4
RH --> H5
RH --> H6
RH --> T2
TP --> T1
GP --> T3
VP --> T4
MG --> X1
MG --> X2
EM --> X5
RH --> X2
AU --> X3
EM --> X4
MG --> X4
@enduml
```

**Relations** : chaque acteur n'accède qu'aux paquetages de son rôle. TP est un acteur *système* (pas de session utilisateur, authentification HMAC). VP et GP sont distincts. **Responsabilité** : ce diagramme fixe le périmètre fonctionnel et sert de base à la matrice rôles × permissions.

**Cohérence métier** : GP lance et calcule, VP approuve (séparation des tâches, cf. `regles-metier.md`) ; seul EX valide un pack pays ; AU n'a aucun cas d'écriture.

## 2. Diagrammes par module

### Module 1 : Multi-entreprises et établissements
```plantuml
@startuml
left to right direction
actor "Admin plateforme" as AP
actor "Admin entreprise" as AE
usecase "Créer entreprise" as U1
usecase "Choisir pays, devise,\nfuseau, langue" as U2
usecase "Activer pack pays" as U3
usecase "Suspendre/réactiver entreprise" as U4
usecase "Créer/modifier établissement" as U5
AP --> U1
AP --> U4
U1 ..> U2 : <<include>>
U1 ..> U3 : <<include>>
AE --> U5
AE --> U2 : <<extend>> modif.
@enduml
```
Acteurs : AP crée le tenant ; AE gère ses établissements. `Créer entreprise` inclut le choix du pays et l'activation du pack (statut du pack déterminant la disponibilité de la paie).

### Module 2 : Authentification et autorisations
```plantuml
@startuml
left to right direction
actor "Utilisateur" as U
actor "Admin entreprise" as AE
usecase "S'authentifier" as A1
usecase "Vérifier 2FA" as A2
usecase "Changer d'entreprise active" as A3
usecase "Gérer sessions" as A4
usecase "Inviter un utilisateur" as A5
usecase "Définir rôles et permissions" as A6
usecase "Affecter rôle + périmètre" as A7
U --> A1
A1 ..> A2 : <<extend>> rôle sensible
U --> A3
U --> A4
AE --> A5
AE --> A6
AE --> A7
A5 ..> A7 : <<include>>
@enduml
```
Le 2FA est une **extension** (obligatoire seulement pour les rôles sensibles). Inviter inclut l'affectation d'un rôle (Membership).

### Module 3 : Gestion des employés
```plantuml
@startuml
left to right direction
actor "Responsable RH" as RH
actor "Employé" as EM
usecase "Créer employé" as E1
usecase "Modifier dossier" as E2
usecase "Consulter historique" as E3
usecase "Importer des employés (lot)" as E4
usecase "Sortir un employé" as E5
usecase "Consulter son profil" as E6
usecase "Créer compte d'accès" as E7
RH --> E1
RH --> E2
RH --> E3
RH --> E4
RH --> E5
EM --> E6
E1 ..> E7 : <<extend>>
E5 ..> E3 : <<include>>
@enduml
```

### Module 4 : Organisation et départements
```plantuml
@startuml
left to right direction
actor "Responsable RH" as RH
usecase "Gérer départements" as O1
usecase "Gérer postes" as O2
usecase "Affecter employé\n(département, poste, manager)" as O3
usecase "Consulter organigramme" as O4
RH --> O1
RH --> O2
RH --> O3
RH --> O4
O3 ..> O1 : <<include>>
O3 ..> O2 : <<include>>
@enduml
```

### Module 5 : Contrats
```plantuml
@startuml
left to right direction
actor "Responsable RH" as RH
actor "Manager" as MG
usecase "Créer contrat" as C1
usecase "Modifier rémunération\n(avenant)" as C2
usecase "Renouveler/terminer contrat" as C3
usecase "Valider un contrat" as C4
usecase "Contrôler conformité\nau pack pays" as C5
RH --> C1
RH --> C2
RH --> C3
MG --> C4
C1 ..> C5 : <<include>>
C2 ..> C5 : <<include>>
C1 ..> C4 : <<extend>> si workflow configuré
@enduml
```

### Module 6 : Congés et absences
```plantuml
@startuml
left to right direction
actor "Employé" as EM
actor "Manager" as MG
actor "Responsable RH" as RH
usecase "Demander un congé" as L1
usecase "Consulter solde" as L2
usecase "Valider / rejeter" as L3
usecase "Annuler sa demande" as L4
usecase "Configurer types et politiques" as L5
usecase "Ajuster un solde" as L6
usecase "Consulter calendrier équipe" as L7
EM --> L1
EM --> L2
EM --> L4
MG --> L3
MG --> L7
RH --> L5
RH --> L6
L1 ..> L2 : <<include>>
L1 ..> L3 : <<include>>
@enduml
```

### Module 7 : Pointage biométrique
```plantuml
@startuml
left to right direction
actor "Terminal pointage" as TP
actor "Responsable RH" as RH
actor "Admin entreprise" as AE
usecase "Envoyer pointages" as B1
usecase "Enregistrer un terminal" as B2
usecase "Associer id terminal ↔ employé" as B3
usecase "Consulter anomalies" as B4
usecase "Corriger un pointage" as B5
usecase "Consulter état des terminaux" as B6
TP --> B1
AE --> B2
RH --> B3
RH --> B4
RH --> B5
AE --> B6
B1 ..> B3 : <<include>>
B5 ..> B4 : <<extend>>
@enduml
```

### Module 8 : Gestion de la paie
```plantuml
@startuml
left to right direction
actor "Gestionnaire paie" as GP
actor "Validateur paie" as VP
actor "Employé" as EM
usecase "Ouvrir période de paie" as Y1
usecase "Saisir éléments variables" as Y2
usecase "Lancer calcul" as Y3
usecase "Simuler (dry-run)" as Y4
usecase "Contrôler résultats" as Y5
usecase "Approuver paie" as Y6
usecase "Clôturer période" as Y7
usecase "Régulariser" as Y8
usecase "Générer bulletins" as Y9
usecase "Exporter écritures comptables" as Y10
usecase "Consulter ses bulletins" as Y11
GP --> Y1
GP --> Y2
GP --> Y3
GP --> Y4
GP --> Y5
VP --> Y6
GP --> Y7
GP --> Y8
GP --> Y10
EM --> Y11
Y3 ..> Y5 : <<include>>
Y7 ..> Y6 : <<include>>
Y7 ..> Y9 : <<include>>
Y4 ..> Y3 : <<extend>>
@enduml
```
La clôture **inclut** l'approbation (impossible de clôturer sans approbation) et la génération des bulletins.

### Module 9 : Règles fiscales et sociales (packs pays)
```plantuml
@startuml
left to right direction
actor "Expert pays" as EX
actor "Admin plateforme" as AP
usecase "Saisir règles avec source" as R1
usecase "Valider pack" as R2
usecase "Publier nouvelle version\n(date d'effet)" as R3
usecase "Consulter règles applicables" as R4
usecase "Importer jours fériés suggérés" as R5
EX --> R1
EX --> R2
AP --> R3
AP --> R5
R2 ..> R1 : <<include>>
R3 ..> R2 : <<include>>
actor "Responsable RH" as RH
RH --> R4
@enduml
```
Une version ne se publie que si le pack est validé.

### Module 10 : Recrutement
```plantuml
@startuml
left to right direction
actor "Responsable RH" as RH
actor "Manager" as MG
usecase "Créer offre" as S1
usecase "Enregistrer candidature" as S2
usecase "Planifier entretien" as S3
usecase "Évaluer candidat" as S4
usecase "Recruter (créer employé)" as S5
RH --> S1
RH --> S2
RH --> S3
MG --> S4
RH --> S5
S5 ..> S4 : <<include>>
@enduml
```
`Recruter` débouche sur le cas « Créer employé » du module 3.

### Module 11 : Formation et compétences
```plantuml
@startuml
left to right direction
actor "Responsable RH" as RH
actor "Employé" as EM
actor "Manager" as MG
usecase "Gérer catalogue de formations" as F1
usecase "Planifier session" as F2
usecase "Inscrire un employé" as F3
usecase "Demander une formation" as F4
usecase "Évaluer compétences" as F5
RH --> F1
RH --> F2
RH --> F3
EM --> F4
MG --> F5
F4 ..> F3 : <<extend>>
@enduml
```

### Module 12 : Workflows configurables
```plantuml
@startuml
left to right direction
actor "Admin entreprise" as AE
actor "Approbateur" as AX
usecase "Définir un workflow\n(étapes, conditions)" as W1
usecase "Versionner la définition" as W2
usecase "Traiter une tâche\n(approuver/rejeter)" as W3
usecase "Déléguer" as W4
usecase "Escalader (automatique)" as W5
AE --> W1
W1 ..> W2 : <<include>>
AX --> W3
AX --> W4
W5 ..> W3 : <<extend>>
@enduml
```
« Approbateur » est un acteur générique : MG, RH ou VP selon la résolution d'approbateur de l'étape.

### Module 13 : Notifications
```plantuml
@startuml
left to right direction
actor "Utilisateur" as U
usecase "Recevoir notification\n(in-app, e-mail)" as N1
usecase "Gérer ses préférences" as N2
actor "Admin entreprise" as AE
usecase "Configurer modèles" as N3
U --> N1
U --> N2
AE --> N3
@enduml
```

### Module 14 : Tableaux de bord et rapports
```plantuml
@startuml
left to right direction
actor "Responsable RH" as RH
actor "Manager" as MG
usecase "Consulter tableau de bord" as D1
usecase "Générer rapport" as D2
usecase "Exporter (CSV/PDF)" as D3
RH --> D1
RH --> D2
MG --> D1
D2 ..> D3 : <<extend>>
@enduml
```
Le périmètre des données dépend du périmètre du rôle (manager : son équipe).

### Module 15 : Audit et sécurité
```plantuml
@startuml
left to right direction
actor "Auditeur" as AU
actor "Admin entreprise" as AE
usecase "Consulter journal d'audit" as Q1
usecase "Filtrer par utilisateur/objet/période" as Q2
usecase "Exporter le journal" as Q3
usecase "Révoquer des sessions" as Q4
usecase "Gérer demandes RGPD\n(export, effacement)" as Q5
AU --> Q1
Q1 ..> Q2 : <<include>>
AU --> Q3
AE --> Q4
AE --> Q5
@enduml
```

## Vérification de cohérence
- Les 15 modules du cahier des charges sont tous couverts (global + un diagramme chacun).
- Chaque cas de création (employé, contrat, congé, paie) a un diagramme de séquence dans `03-sequences.md` et un diagramme d'état dans `05-etats.md`.
- Séparation des tâches paie (GP ≠ VP) cohérente avec `architecture.md` §10 et `regles-metier.md`.
- Hypothèse à confirmer : « Importer des employés (lot) » est un cas ajouté par rapport au cahier des charges.
