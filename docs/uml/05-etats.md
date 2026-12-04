# 05 : Diagrammes d'états

Mermaid (`stateDiagram-v2`). Chaque diagramme définit **les valeurs autorisées du champ `status`** de la classe correspondante (`02-classes.md`). Toute transition non dessinée est interdite et doit être refusée par le service.

## 1. Employé

```mermaid
stateDiagram-v2
  [*] --> Candidat
  Candidat --> Embauche: contrat signé
  Embauche --> Actif: date d'entrée atteinte
  Actif --> Suspendu: suspension
  Suspendu --> Actif: reprise
  Actif --> Sorti: départ
  Suspendu --> Sorti: départ
  Sorti --> [*]
```
Un employé `Sorti` n'est jamais supprimé (conservation légale, historique, paie). Seul `Actif` est pris en compte pour pointage et congés ; `Sorti` reste lisible et soumis aux règles de rétention.

## 2. Contrat

```mermaid
stateDiagram-v2
  [*] --> Brouillon
  Brouillon --> EnValidation: soumission (workflow)
  EnValidation --> Brouillon: rejet
  EnValidation --> Valide: approbation
  Brouillon --> Valide: sans workflow
  Valide --> Actif: date de début atteinte
  Actif --> Suspendu: suspension
  Suspendu --> Actif: reprise
  Actif --> Termine: échéance ou rupture
  Suspendu --> Termine
  Termine --> [*]
```
Un avenant ne change pas l'état : il ajoute un `ContractSalary` daté.

## 3. Demande de congé

```mermaid
stateDiagram-v2
  [*] --> EnAttente: demande + solde réservé
  EnAttente --> Approuve: dernière étape approuvée (solde débité)
  EnAttente --> Rejete: rejet (réserve libérée)
  EnAttente --> Annule: annulation par l'employé (réserve libérée)
  Approuve --> Annule: annulation avant début (solde recrédité)
  Approuve --> Pris: date de fin dépassée
  Rejete --> [*]
  Annule --> [*]
  Pris --> [*]
```

## 4. Instance de workflow et tâche

```mermaid
stateDiagram-v2
  state "Instance" as I {
    [*] --> EnCours
    EnCours --> EnCours: étape approuvée, étape suivante
    EnCours --> Approuvee: dernière étape approuvée
    EnCours --> Rejetee: rejet
    EnCours --> Annulee: annulation du demandeur
    Approuvee --> [*]
    Rejetee --> [*]
    Annulee --> [*]
  }
  state "Tâche" as T {
    [*] --> Ouverte
    Ouverte --> Approuvee_t: approuvée
    Ouverte --> Rejetee_t: rejetée
    Ouverte --> Escaladee: délai dépassé
    Escaladee --> Ouverte: réassignée au N+2
    Ouverte --> Deleguee: délégation
    Deleguee --> Ouverte: réassignée au délégué
  }
```
L'escalade et la délégation concernent la **tâche** ; l'**instance** reste `EnCours`. Cohérent avec `architecture.md` §11 (qui dessine l'escalade au niveau instance par simplification ; la référence est ce diagramme).

## 5. Pointage : journal brut et jour calculé

```mermaid
stateDiagram-v2
  state "RawPunch" as R {
    [*] --> Recu
    Recu --> Normalise: employé résolu
    Recu --> Orphelin: id terminal inconnu
    Orphelin --> Normalise: association créée
  }
  state "DailyAttendance" as D {
    [*] --> Calcule
    Calcule --> AAnomalie: anomalie détectée
    AAnomalie --> Calcule: correction approuvée et recalcul
    Calcule --> Verrouille: clôture de période
    AAnomalie --> Verrouille: clôture avec anomalie acceptée
    Verrouille --> [*]
  }
```
`Verrouille` interdit le recalcul : une correction ultérieure passe par une régularisation de paie.

## 6. Période de paie et run de paie

```mermaid
stateDiagram-v2
  state "PayrollPeriod" as P {
    [*] --> Ouverte
    Ouverte --> Cloturee: run clos
    Cloturee --> [*]
  }
  state "PayrollRun" as R {
    [*] --> Brouillon
    Brouillon --> Calcule: calcul réussi (async)
    Brouillon --> Brouillon: calcul avec erreurs
    Calcule --> Brouillon: recalcul
    Calcule --> EnVerification: soumission
    EnVerification --> Brouillon: rejet
    EnVerification --> Approuve: approbation VP
    Approuve --> Clos: clôture
    Clos --> [*]
  }
```
Une simulation (`is_simulation = true`) ne dépasse jamais `Calcule`. `Clos` est immuable ; la correction est une `Regularization`.

## 7. Pack pays

```mermaid
stateDiagram-v2
  [*] --> Draft
  Draft --> Sourced: valeurs saisies avec source_url
  Sourced --> Draft: valeur manquante ou contestée
  Sourced --> Validated: relecture expert + tests OK
  Validated --> Sourced: nouvelle version non encore revue
  Validated --> Deprecated: remplacé par une nouvelle version
  Deprecated --> [*]
```
`payroll_status` (`non_disponible` / `brouillon` / `validé`) découle de ces états : la paie n'est activable qu'en `Validated`.

## 8. Entreprise (tenant) et terminal

```mermaid
stateDiagram-v2
  state "Company" as C {
    [*] --> Active
    Active --> Suspendue: impayé ou décision plateforme
    Suspendue --> Active: régularisation
    Active --> Archivee: résiliation
    Suspendue --> Archivee
    Archivee --> [*]
  }
  state "Device" as D {
    [*] --> Enregistre
    Enregistre --> Actif: premier échange réussi
    Actif --> HorsLigne: aucune synchro depuis le seuil
    HorsLigne --> Actif: synchro reprise
    Actif --> Desactive: retrait par l'admin
    HorsLigne --> Desactive
    Desactive --> [*]
  }
```
Entreprise suspendue : lecture refusée sauf export de données ; ingestion de pointage refusée ; archivage = conservation selon la rétention légale, pas de suppression immédiate.

## Vérification de cohérence
- Chaque `status` des classes de `02-classes.md` est défini ici (Employee, Contract, LeaveRequest, WorkflowInstance/Task, RawPunch, DailyAttendance, PayrollPeriod/Run, CountryPack, Company, Device).
- Les transitions déclenchées par les séquences (`03`) existent : p. ex. « réservation → débit » (3), « calculé → soumis → approuvé → clos » (6).
- **Écart relevé et corrigé** : `architecture.md` §11 dessinait l'escalade au niveau de l'instance ; il a été aligné sur ce fichier (escalade au niveau de la tâche).
