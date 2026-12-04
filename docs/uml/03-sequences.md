# 03 : Diagrammes de séquence

Mermaid (`sequenceDiagram`). Participants communs : `API` (vue DRF), `Perm` (PermissionService), `Svc` (service métier de l'app), `DB` (MySQL), `Outbox` (table outbox), `Celery` (workers), `Wf` (moteur de workflow).

Toute requête authentifiée passe d'abord par : session valide → `Membership` dans le tenant (`X-Company-Id`) → permission → périmètre (cf. `architecture.md` §2 et §7). Cette étape est résumée par « contrôle d'accès » pour ne pas répéter 6 fois le même schéma.

## 1. Création d'un employé

**Acteurs** : RH (initiateur). **Participants** : API, Perm, EmployeeService, DB, Outbox. **Responsabilité** : garantir l'unicité du matricule par entreprise, créer dossier + affectation + historique **atomiquement**, déclencher audit et invitation de façon fiable.

```mermaid
sequenceDiagram
  actor RH as Responsable RH
  participant API
  participant Perm
  participant Svc as EmployeeService
  participant DB
  participant Outbox
  RH->>API: POST /api/v1/employees (données)
  API->>Perm: contrôle d'accès (employee.employee.create, périmètre)
  Perm-->>API: autorisé
  API->>API: validation serializer
  API->>Svc: create_employee(company, data)
  Svc->>DB: BEGIN
  Svc->>DB: vérifier matricule unique (company, matricule)
  alt matricule déjà utilisé
    Svc-->>API: erreur EMPLOYEE_MATRICULE_EXISTS
    API-->>RH: 409 {code, message, request_id}
  else
    Svc->>DB: INSERT Employee, EmployeeSensitive (chiffré)
    Svc->>DB: INSERT Assignment (département, poste, manager)
    Svc->>DB: INSERT LeaveBalance initiaux (selon politique)
    Svc->>DB: INSERT EmployeeHistory (création)
    Svc->>Outbox: INSERT employee.created
    Svc->>DB: COMMIT
    API-->>RH: 201 Employee
  end
  Note over Outbox: relais asynchrone → AuditLog + Notification (+ invitation compte si demandée)
```

**Relations / cohérence** : les soldes de congé initiaux sont créés dans la même transaction (sinon un employé sans solde bloquerait la demande de congé du diagramme 3). L'invitation de compte est optionnelle (extension du cas d'utilisation « Créer employé »). Statut initial : `candidat → embauché` ou `actif` selon la date d'entrée (cf. `05-etats.md`).

## 2. Création d'un contrat

**Acteurs** : RH, éventuellement MG (validation). **Responsabilité** : empêcher les chevauchements, vérifier la conformité au pack pays sans inventer de règle, dater la rémunération.

```mermaid
sequenceDiagram
  actor RH as Responsable RH
  participant API
  participant Perm
  participant Svc as ContractService
  participant Loc as LocalizationService
  participant DB
  participant Wf
  participant Outbox
  RH->>API: POST /api/v1/contracts
  API->>Perm: contrôle d'accès (contracts.contract.create)
  API->>Svc: create_contract(employee, data)
  Svc->>DB: BEGIN
  Svc->>DB: employé actif ou embauché ?
  Svc->>DB: chevauchement avec un contrat existant ?
  alt chevauchement et allow_concurrent_contracts = false
    Svc-->>API: erreur CONTRACT_OVERLAP
    API-->>RH: 409
  else
    Svc->>Loc: check_compliance(contract, pays, date)
    alt pack validé pour cette règle
      Loc-->>Svc: violations bloquantes éventuelles
    else pack non validé ou règle absente
      Loc-->>Svc: avertissement "règle non vérifiable"
    end
    Svc->>DB: INSERT Contract(status=brouillon), ContractSalary(valid_from)
    opt workflow de contrat configuré
      Svc->>Wf: start(contract, définition active)
      Wf-->>Svc: instance créée, status=en_validation
    end
    Svc->>DB: INSERT EmployeeHistory
    Svc->>Outbox: INSERT contract.created
    Svc->>DB: COMMIT
    API-->>RH: 201 Contract (+ avertissements)
  end
```

**Cohérence** : sans workflow, le contrat passe directement à `actif` à sa date de début. Les « avertissements » respectent la règle « ne jamais inventer » : si le pack n'est pas `validated`, le système ne bloque pas sur une valeur qu'il ne connaît pas, il l'affiche comme non vérifiée.

## 3. Demande et validation de congé

**Acteurs** : EM (demandeur), MG (approbateur). **Responsabilité** : contrôler solde et chevauchement, router l'approbation, débiter le solde **uniquement à l'approbation finale**, de façon atomique.

```mermaid
sequenceDiagram
  actor EM as Employé
  actor MG as Manager
  participant API
  participant Svc as LeaveService
  participant Wf
  participant DB
  participant Outbox
  EM->>API: POST /api/v1/me/leave-requests
  API->>Svc: request_leave(employee, type, dates)
  Svc->>DB: calcul jours ouvrés (calendrier, fériés validés, horaire)
  Svc->>DB: solde suffisant ? chevauchement ?
  alt invalide
    Svc-->>API: erreur LEAVE_INSUFFICIENT_BALANCE / LEAVE_OVERLAP
    API-->>EM: 422
  else valide
    Svc->>DB: INSERT LeaveRequest(status=en_attente) + réserve du solde
    Svc->>Wf: start(LeaveRequest)
    Wf->>DB: INSERT WorkflowInstance + WorkflowTask(assigné=résolu: manager N+1)
    Svc->>Outbox: INSERT leave.requested
    API-->>EM: 201
  end
  Note over Outbox: notification au manager
  MG->>API: POST /api/v1/tasks/{id}/decide {approve}
  API->>Wf: decide(task, utilisateur, décision)
  Wf->>Wf: contrôle: tâche assignée à ce user (ou délégué)
  alt étape suivante existe
    Wf->>DB: nouvelle WorkflowTask
  else dernière étape approuvée
    Wf->>Svc: handler leave_approved(request)
    Svc->>DB: BEGIN
    Svc->>DB: LeaveLedgerEntry(delta négatif) + LeaveBalance
    Svc->>DB: LeaveRequest.status = approuvé
    Svc->>DB: COMMIT
    Svc->>Outbox: INSERT leave.approved
  else rejet
    Wf->>Svc: handler leave_rejected(request)
    Svc->>DB: libérer la réserve, status = rejeté
  end
  API-->>MG: 200
```

**Cohérence** : le solde est **réservé** à la demande (évite deux demandes simultanées qui dépassent le solde), **débité** à l'approbation, **rendu** au rejet/annulation. Le moteur de workflow appelle un *handler* enregistré (pas d'import de `leaves` par `workflows`).

## 4. Importation biométrique

**Acteurs** : TP (système). **Responsabilité** : ingérer sans perte, sans doublon, et sans bloquer sur les anomalies. Deux modes : *push* (le terminal envoie) et *pull* (un poller interroge).

```mermaid
sequenceDiagram
  participant TP as Terminal
  participant API as Endpoint ingestion
  participant Poll as Poller Celery
  participant Ad as DeviceAdapter
  participant DB
  participant Celery
  alt mode push
    TP->>API: POST /api/v1/device/punches + signature HMAC
    API->>DB: charger Device (clé), vérifier signature + horodatage
    alt signature invalide
      API-->>TP: 401 (journalisé, aucun enregistrement)
    else
      API->>Ad: parse(payload)
      Ad-->>API: liste de punches
    end
  else mode pull (planifié)
    Poll->>Ad: fetch_punches(device, depuis last_sync_at)
    Ad->>TP: requête protocole du constructeur
    TP-->>Ad: pointages
    Ad-->>Poll: liste de punches
  end
  loop pour chaque punch
    API->>DB: INSERT RawPunch ON DUPLICATE (dedup_key) ignorer
  end
  DB-->>API: n insérés, m doublons
  API->>DB: mettre à jour last_sync_at
  API->>Celery: normalize_punches(device, lot)
  API-->>TP: 200 {reçus, doublons}
  Celery->>DB: lire RawPunch non normalisés
  Celery->>DB: résoudre DeviceEmployeeMapping(device_user_id → employé)
  alt employé non associé
    Celery->>DB: INSERT AttendanceAnomaly(kind=utilisateur_inconnu)
  else
    Celery->>DB: INSERT AttendanceEvent (UTC)
  end
  Celery->>Celery: déclencher compute_attendance(employé, jours concernés)
```

**Cohérence** : `RawPunch` est stocké **avant** toute résolution (on ne perd jamais un événement même si l'employé est inconnu) ; l'événement tardif ou hors ordre est accepté et déclenche un **recalcul** des jours concernés. Aucun gabarit biométrique n'apparaît dans le flux.

## 5. Calcul des présences

**Responsabilité** : transformer les événements en heures travaillées, retards, heures supplémentaires et anomalies, **par employé et par jour**, de façon idempotente.

```mermaid
sequenceDiagram
  participant Celery as Tâche compute_attendance
  participant DB
  participant Outbox
  Celery->>DB: charger employé, WorkSchedule du jour, fuseau établissement
  Celery->>DB: événements du jour (UTC → fuseau local)
  Celery->>DB: congés approuvés et jours fériés validés du jour
  Celery->>Celery: appairer entrées/sorties
  alt séquence incohérente (entrée sans sortie, doublon proche)
    Celery->>DB: INSERT AttendanceAnomaly
  end
  Celery->>Celery: heures travaillées, retard, heures supp. (selon horaire)
  alt jour déjà verrouillé (période close)
    Celery-->>Celery: ignorer, journaliser (corrections via régularisation)
  else
    Celery->>DB: UPSERT DailyAttendance (status calculé)
    Celery->>Outbox: attendance.day_computed
  end
```

**Cohérence** : le calcul est **idempotent** (UPSERT sur `(employé, jour)`) pour pouvoir être relancé après correction. Les règles de décompte des heures supplémentaires sont des **règles du pack pays** : tant que le pack n'est pas validé, seul le calcul brut (heures totales) est produit, sans classification légale. Une correction (`AttendanceCorrection`) approuvée relance ce calcul.

## 6. Calcul et validation de paie

**Acteurs** : GP, VP. **Responsabilité** : calcul reproductible, parallèle, puis approbation séparée et clôture immuable.

```mermaid
sequenceDiagram
  actor GP as Gestionnaire paie
  actor VP as Validateur paie
  participant API
  participant Svc as PayrollService
  participant Celery
  participant Calc as Calculateur pays
  participant Wf
  participant DB
  participant Outbox
  GP->>API: POST /api/v1/payroll/runs (période) + Idempotency-Key
  API->>Svc: start_run(period)
  Svc->>DB: pack payroll_status = validated ? (sinon: refus, ou simulation seule)
  Svc->>DB: INSERT PayrollRun(brouillon) + PayrollInputSnapshot
  API-->>GP: 202 {job}
  Svc->>Celery: chord(calculate_employee × N) puis consolidate
  loop par employé (parallèle)
    Celery->>DB: lire snapshot (contrat, présences, congés, variables)
    Celery->>Calc: calculate(snapshot, RuleSet valide à la date)
    Calc-->>Celery: lignes (Decimal)
    Celery->>DB: INSERT Payslip + PayslipLine (rule_ref)
  end
  Celery->>DB: consolidate: contrôles de cohérence, totaux
  alt écarts bloquants
    Celery->>DB: status = brouillon + liste d'erreurs
  else
    Celery->>DB: status = calculé
  end
  GP->>API: POST /runs/{id}/submit
  API->>Wf: start(PayrollRun) → tâche pour VP
  VP->>API: POST /tasks/{id}/decide {approve}
  Wf->>Wf: contrôle: VP ≠ GP initiateur
  Wf->>Svc: handler payroll_approved
  GP->>API: POST /runs/{id}/close
  API->>Svc: close_run
  Svc->>DB: BEGIN
  Svc->>DB: status = clos, verrouiller période, PayrollJournalEntry
  Svc->>DB: COMMIT
  Svc->>Outbox: payroll.closed → AuditLog, notification
  Outbox->>Celery: generate_payslips_pdf (async)
```

**Cohérence** : la séparation GP ≠ VP est vérifiée par le **moteur de workflow** (règle `exclude_initiator`). Une **simulation** suit le même flux jusqu'à « calculé » sans `PayrollJournalEntry` ni verrouillage. Après clôture, seule une `Regularization` sur une période ultérieure peut corriger. Idempotence par `Idempotency-Key` : un double-clic ne crée pas deux runs.

## Vérification de cohérence entre diagrammes
- Les sorties du diagramme 4 (événements) alimentent le 5 ; les sorties du 5 (`DailyAttendance`) et du 3 (congés approuvés) alimentent le snapshot du 6.
- Les états cités (`en_attente`, `approuvé`, `calculé`, `clos`…) sont ceux de `05-etats.md`.
- Chaque écriture sensible écrit dans l'outbox → audit (cf. `02-classes.md` vue 5).
