# 02 : Diagramme de classes

Mermaid (`classDiagram`). Le modèle est découpé en 5 vues pour rester lisible ; elles forment **un seul modèle** : les classes citées dans plusieurs vues portent le même nom.

## Conventions
- `TenantModel` (abstrait) : tout modèle métier hérite de lui, donc porte `company` (cf. `architecture.md` §2). Pour lisibilité, l'héritage n'est dessiné qu'une fois (vue 1) ; **toutes les classes marquées `<<tenant>>` en héritent**.
- `Decimal` pour tout montant. Dates/heures en UTC.
- `valid_from/valid_to` = valeur datée, historisée.
- Données **globales** (hors tenant) : `Country`, `Currency`, `Language`, `CountryPack` et ses règles, `User`.

## Vue 1 : Tenants, identité, permissions

```mermaid
classDiagram
  class TenantModel {
    <<abstract>>
    +Company company
    +DateTime created_at
    +DateTime updated_at
    +User created_by
    +int version
  }
  class Country { +String iso2 +String name }
  class Currency { +String code +int decimals }
  class Language { +String code }
  class Company {
    +String name
    +String timezone
    +String status
    +bool allow_concurrent_contracts
  }
  class Establishment {
    +String name
    +String timezone
    +String address
  }
  class User {
    +String email
    +String password_hash
    +bool totp_enabled
    +String status
  }
  class Membership {
    +String status
    +String scope_type
    +int scope_ref
  }
  class Role {
    +String name
    +bool is_system
  }
  class Permission { +String code }
  class Session {
    +String key
    +DateTime expires_at
    +Company active_company
  }
  Company "1" --> "*" Establishment
  Company "*" --> "1" Country
  Company "*" --> "1" Currency : devise de paie
  Company "*" --> "1" Language : langue par défaut
  User "1" --> "*" Membership
  Company "1" --> "*" Membership
  Membership "*" --> "1" Role
  Role "*" --> "*" Permission
  User "1" --> "*" Session
  Company "1" --> "1" CountryPack : pack actif
  TenantModel <|-- Establishment
  TenantModel <|-- Membership
  TenantModel <|-- Role
```

**Responsabilités** : `Company` = tenant et porte la juridiction ; `Membership` relie un utilisateur à une entreprise avec un rôle et un **périmètre** (`scope_type` : company, establishment, department, subordinates, self) ; `Permission.code` au format `module.ressource.action`. `Role` peut être système (global à la plateforme, copié) ou personnalisé par entreprise.

## Vue 2 : Organisation, employés, contrats

```mermaid
classDiagram
  class Department {
    <<tenant>>
    +String name
    +String code
  }
  class Position {
    <<tenant>>
    +String title
  }
  class Employee {
    <<tenant>>
    +String matricule
    +String first_name
    +String last_name
    +Date birth_date
    +String status
    +Date hire_date
    +Date exit_date
  }
  class EmployeeSensitive {
    <<tenant>>
    +bytes national_id_enc
    +bytes iban_enc
  }
  class Assignment {
    <<tenant>>
    +Date valid_from
    +Date valid_to
  }
  class Contract {
    <<tenant>>
    +String type
    +Date start_date
    +Date end_date
    +Decimal working_time_rate
    +String status
  }
  class ContractSalary {
    <<tenant>>
    +Decimal base_amount
    +String period_unit
    +Date valid_from
    +Date valid_to
  }
  class EmployeeHistory {
    <<tenant>>
    +String field
    +String old_value
    +String new_value
    +DateTime changed_at
  }
  Department "1" --> "*" Department : parent
  Establishment "1" --> "*" Department
  Employee "1" --> "0..1" EmployeeSensitive
  Employee "1" --> "*" Assignment
  Assignment "*" --> "1" Department
  Assignment "*" --> "1" Position
  Assignment "*" --> "0..1" Employee : manager
  Employee "1" --> "*" Contract
  Contract "1" --> "*" ContractSalary
  Contract "*" --> "1" Establishment
  Employee "1" --> "*" EmployeeHistory
  Employee "0..1" --> "0..1" User : compte d'accès
```

**Responsabilités** : `Assignment` est la source du manager et du département (daté, pour reconstituer l'organigramme passé). `ContractSalary` est daté : un avenant crée une nouvelle ligne, jamais une modification. `EmployeeSensitive` isole les données chiffrées pour limiter l'accès. Le rattachement unique employé ↔ utilisateur évite qu'un compte voie plusieurs dossiers sans `Membership`.

## Vue 3 : Congés, workflows

```mermaid
classDiagram
  class LeaveType {
    <<tenant>>
    +String name
    +bool paid
    +bool needs_balance
  }
  class LeavePolicy {
    <<tenant>>
    +Decimal accrual_per_period
    +String accrual_unit
    +Decimal max_carry_over
    +Date valid_from
    +Date valid_to
  }
  class LeaveBalance {
    <<tenant>>
    +Decimal available
    +Date as_of
  }
  class LeaveLedgerEntry {
    <<tenant>>
    +Decimal delta
    +String reason
    +DateTime posted_at
  }
  class LeaveRequest {
    <<tenant>>
    +Date start_date
    +Date end_date
    +Decimal days
    +String status
    +String comment
  }
  class PublicHoliday {
    <<tenant>>
    +Date day
    +String label
    +bool validated
  }
  class WorkflowDefinition {
    <<tenant>>
    +String request_type
    +int definition_version
    +bool active
  }
  class WorkflowStep {
    <<tenant>>
    +int position
    +String approver_rule
    +String condition_expr
    +int timeout_hours
  }
  class WorkflowInstance {
    <<tenant>>
    +String target_type
    +int target_id
    +int definition_version
    +String status
  }
  class WorkflowTask {
    <<tenant>>
    +String status
    +DateTime due_at
    +DateTime decided_at
    +String decision_comment
  }
  class Delegation {
    <<tenant>>
    +Date from_date
    +Date to_date
  }
  LeaveType "1" --> "*" LeavePolicy
  Employee "1" --> "*" LeaveBalance
  LeaveType "1" --> "*" LeaveBalance
  LeaveBalance "1" --> "*" LeaveLedgerEntry
  Employee "1" --> "*" LeaveRequest
  LeaveType "1" --> "*" LeaveRequest
  LeaveRequest "1" --> "0..1" WorkflowInstance
  WorkflowDefinition "1" --> "*" WorkflowStep
  WorkflowDefinition "1" --> "*" WorkflowInstance
  WorkflowInstance "1" --> "*" WorkflowTask
  WorkflowStep "1" --> "*" WorkflowTask
  WorkflowTask "*" --> "1" User : assigné
  Delegation "*" --> "1" User : délégant
  Delegation "*" --> "1" User : délégué
```

**Responsabilités** : `LeaveBalance.available` est une valeur dérivée **recalculable** depuis `LeaveLedgerEntry` (journal immuable des mouvements : crédit, débit, ajustement) : traçabilité. `WorkflowInstance` cible un objet par (`target_type`, `target_id`) et **fige** `definition_version`. Le moteur ne connaît pas `LeaveRequest` : le module congés s'enregistre comme handler (cf. `architecture.md` §11).

## Vue 4 : Pointage

```mermaid
classDiagram
  class Device {
    <<tenant>>
    +String name
    +String vendor
    +String mode
    +String secret_ref
    +String timezone
    +DateTime last_sync_at
    +String status
  }
  class DeviceEmployeeMapping {
    <<tenant>>
    +String device_user_id
    +Date valid_from
    +Date valid_to
  }
  class RawPunch {
    <<tenant>>
    +String device_user_id
    +DateTime device_time
    +DateTime received_at
    +String direction
    +String method
    +String dedup_key
    +String payload
  }
  class AttendanceEvent {
    <<tenant>>
    +DateTime occurred_at_utc
    +String direction
    +String method
    +String source
  }
  class WorkSchedule {
    <<tenant>>
    +String name
    +String pattern
    +Date valid_from
    +Date valid_to
  }
  class DailyAttendance {
    <<tenant>>
    +Date day
    +Decimal worked_hours
    +Decimal overtime_hours
    +int late_minutes
    +String status
  }
  class AttendanceAnomaly {
    <<tenant>>
    +String kind
    +String status
  }
  class AttendanceCorrection {
    <<tenant>>
    +DateTime requested_time
    +String reason
    +String status
  }
  Establishment "1" --> "*" Device
  Device "1" --> "*" DeviceEmployeeMapping
  Employee "1" --> "*" DeviceEmployeeMapping
  Device "1" --> "*" RawPunch
  RawPunch "1" --> "0..1" AttendanceEvent : normalisé en
  Employee "1" --> "*" AttendanceEvent
  Employee "*" --> "*" WorkSchedule
  Employee "1" --> "*" DailyAttendance
  DailyAttendance "1" --> "*" AttendanceAnomaly
  DailyAttendance "1" --> "*" AttendanceCorrection
  AttendanceCorrection "1" --> "0..1" WorkflowInstance
```

**Responsabilités** : `RawPunch` est **immuable** (append-only, `dedup_key` unique) ; `AttendanceEvent` est la version normalisée (UTC, employé résolu) et peut être régénérée. `DailyAttendance` est le résultat calculé, **verrouillable** à la clôture de période. Aucun gabarit biométrique : `method` n'enregistre que le mode de vérification (`fingerprint|face|card|pin|manual`).

## Vue 5 : Paie, localisation, transverse

```mermaid
classDiagram
  class CountryPack {
    +String status
    +String payroll_status
    +String reviewed_by
    +DateTime reviewed_at
  }
  class RuleSet {
    +Date valid_from
    +Date valid_to
    +String source_url
    +String rounding_mode
  }
  class Contribution {
    +String code
    +Decimal rate
    +String base
    +String payer
  }
  class TaxBracket {
    +Decimal lower
    +Decimal upper
    +Decimal rate
  }
  class Ceiling {
    +String code
    +Decimal amount
  }
  class PayrollPeriod {
    <<tenant>>
    +Date start_date
    +Date end_date
    +String status
  }
  class PayrollRun {
    <<tenant>>
    +String status
    +String pack_version_ref
    +bool is_simulation
    +DateTime calculated_at
    +String idempotency_key
  }
  class PayrollInputSnapshot {
    <<tenant>>
    +String data
    +String checksum
  }
  class VariablePayItem {
    <<tenant>>
    +String type
    +Decimal amount
    +String comment
  }
  class Payslip {
    <<tenant>>
    +Decimal gross
    +Decimal net
    +Currency currency
    +String file_ref
  }
  class PayslipLine {
    <<tenant>>
    +String code
    +String kind
    +Decimal base
    +Decimal rate
    +Decimal amount
    +String rule_ref
  }
  class PayrollJournalEntry {
    <<tenant>>
    +String account
    +Decimal debit
    +Decimal credit
  }
  class Regularization {
    <<tenant>>
    +String reason
    +Decimal amount
  }
  class OutboxEvent {
    <<tenant>>
    +String type
    +String payload
    +String status
    +DateTime published_at
  }
  class AuditLog {
    <<tenant>>
    +String action
    +String object_type
    +int object_id
    +String before_after
    +DateTime at
    +String request_id
  }
  class Notification {
    <<tenant>>
    +String channel
    +String status
    +DateTime read_at
  }
  CountryPack "1" --> "*" RuleSet
  RuleSet "1" --> "*" Contribution
  RuleSet "1" --> "*" TaxBracket
  RuleSet "1" --> "*" Ceiling
  PayrollPeriod "1" --> "*" PayrollRun
  PayrollRun "*" --> "1" RuleSet : appliqué
  PayrollRun "1" --> "*" PayrollInputSnapshot
  PayrollRun "1" --> "*" Payslip
  Payslip "*" --> "1" Employee
  Payslip "*" --> "1" Contract
  Payslip "1" --> "*" PayslipLine
  PayrollRun "1" --> "*" PayrollJournalEntry
  Employee "1" --> "*" VariablePayItem
  PayrollPeriod "1" --> "*" VariablePayItem
  Payslip "1" --> "*" Regularization
  PayrollRun "1" --> "0..1" WorkflowInstance : approbation
  User "1" --> "*" Notification
```

**Responsabilités** : `PayrollRun` fige le `RuleSet` utilisé et un instantané des entrées (`PayrollInputSnapshot` avec `checksum`) → recalcul à l'identique. `PayslipLine.rule_ref` pointe la règle source (traçabilité). `Regularization` est le **seul** moyen de corriger une paie clôturée. `OutboxEvent`/`AuditLog`/`Notification` sont alimentés par les services, jamais importés par les modules métier.

## Vue 6 (module périphérique) : Recrutement et formation

```mermaid
classDiagram
  class JobOpening {
    <<tenant>>
    +String title
    +String status
    +Date open_date
  }
  class Candidate {
    <<tenant>>
    +String full_name
    +String email
    +String consent_status
  }
  class Application {
    <<tenant>>
    +String stage
    +String status
  }
  class Interview {
    <<tenant>>
    +DateTime scheduled_at
    +String feedback
    +int score
  }
  class Course {
    <<tenant>>
    +String title
    +int duration_hours
  }
  class TrainingSession {
    <<tenant>>
    +Date start_date
    +int capacity
  }
  class Enrollment {
    <<tenant>>
    +String status
    +String result
  }
  class Skill {
    <<tenant>>
    +String name
  }
  class EmployeeSkill {
    <<tenant>>
    +int level
    +Date assessed_on
  }
  JobOpening "1" --> "*" Application
  Candidate "1" --> "*" Application
  Application "1" --> "*" Interview
  Application "0..1" --> "0..1" Employee : devient
  Course "1" --> "*" TrainingSession
  TrainingSession "1" --> "*" Enrollment
  Employee "1" --> "*" Enrollment
  Employee "1" --> "*" EmployeeSkill
  Skill "1" --> "*" EmployeeSkill
  Course "*" --> "*" Skill : développe
```

`Candidate.consent_status` : le traitement de données de candidats exige une trace du consentement/base légale (à préciser par pays).

## Vérification de cohérence
- Chaque cas d'utilisation de `01` a au moins une classe porteuse (ex. « Régulariser » → `Regularization`, « Associer id terminal ↔ employé » → `DeviceEmployeeMapping`).
- Cohérence avec `architecture.md` : `Membership`, `OutboxEvent`, `RawPunch`/`AttendanceEvent`, version de définition de workflow figée, pack `draft/sourced/validated`.
- Les états utilisés (`status`) sont définis dans `05-etats.md`.
- **Point ouvert** : `Company.allow_concurrent_contracts` matérialise la question non tranchée « plusieurs contrats simultanés ? » ; la valeur par défaut est `false`.
- **Point ouvert** : les clés primaires (BIGINT vs UUID exposé) ne sont pas fixées dans ce modèle logique.
