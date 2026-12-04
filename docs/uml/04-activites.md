# 04 : Diagrammes d'activité

Mermaid n'a pas de diagramme d'activité UML natif : on utilise `flowchart` avec la convention suivante : `([ ])` = début/fin, `{ }` = décision, `[ ]` = action, `subgraph` = couloir (partition).

## 1. Intégration d'un employé (embauche)

**Acteurs** : RH, Employé, système. **Responsabilité** : du dossier à l'accès self-service.

```mermaid
flowchart TD
  start([Décision d'embauche]) --> A
  subgraph RH
    A[Créer le dossier employé] --> B[Affecter département, poste, manager]
    B --> C[Créer le contrat]
    C --> D{Workflow de contrat configuré ?}
    D -- oui --> E[Soumettre à validation]
    E --> F{Approuvé ?}
    F -- non --> C
    F -- oui --> G
    D -- non --> G[Activer le contrat]
    G --> H[Associer id terminal de pointage]
    H --> I[Inviter l'employé]
  end
  subgraph Système
    I --> J[Créer Membership rôle Employé, périmètre self]
    J --> K[Envoyer invitation]
  end
  subgraph Employé
    K --> L[Activer le compte, définir mot de passe, 2FA si requis]
  end
  L --> fin([Employé actif avec accès self-service])
```

**Cohérence** : correspond aux séquences 1 et 2 ; la boucle « non approuvé → créer le contrat » correspond à la transition `EnValidation → Brouillon` (cf. états). L'association au terminal est facultative mais requise pour la prise en compte des pointages.

## 2. Demande de congé

```mermaid
flowchart TD
  start([Besoin de congé]) --> A[Employé saisit type et dates]
  A --> B{Dates valides, pas de chevauchement ?}
  B -- non --> A
  B -- oui --> C{Solde suffisant ?}
  C -- non --> X([Demande refusée avec message])
  C -- oui --> D[Réserver le solde]
  D --> E[Créer la tâche pour le manager]
  E --> F{Décision}
  F -- délai dépassé --> G[Escalade au N+2]
  G --> F
  F -- rejet --> H[Libérer la réserve] --> R([Rejetée, employé notifié])
  F -- approbation --> I{Étape suivante ?}
  I -- oui --> E
  I -- non --> J[Débiter le solde, écrire le journal]
  J --> K[Mettre à jour le calendrier]
  K --> OK([Approuvée, employé notifié])
```

## 3. Cycle de paie mensuel (générique)

La périodicité (mensuelle, bimensuelle…) vient de la configuration/pack du pays ; le flux est identique.

```mermaid
flowchart TD
  start([Fin de période]) --> A[GP ouvre la période]
  A --> B[Vérifier présences et congés clôturés]
  B --> C{Anomalies de pointage restantes ?}
  C -- oui --> D[RH corrige] --> B
  C -- non --> E[GP saisit les éléments variables]
  E --> F{Pack pays validé ?}
  F -- non --> S[Simulation uniquement] --> Z([Fin sans clôture])
  F -- oui --> G[Lancer le calcul]
  G --> H{Contrôles de cohérence OK ?}
  H -- non --> I[Corriger entrées] --> G
  H -- oui --> J[GP soumet]
  J --> K{VP approuve ?}
  K -- non --> I
  K -- oui --> L[Clôturer : verrouillage + écritures comptables]
  L --> M[Générer les bulletins PDF]
  M --> N[Notifier les employés]
  N --> O([Paie clôturée])
  O --> P{Erreur découverte plus tard ?}
  P -- oui --> Q[Régularisation sur période suivante]
```

## 4. Traitement d'un pointage

```mermaid
flowchart TD
  start([Pointage au terminal]) --> A{Mode}
  A -- push --> B[Envoi signé HMAC]
  A -- pull --> C[Poller récupère le lot]
  B --> D{Signature valide ?}
  D -- non --> X([Rejet 401 journalisé])
  D -- oui --> E
  C --> E[Écrire RawPunch avec déduplication]
  E --> F{Employé associé au terminal ?}
  F -- non --> G[Créer anomalie utilisateur inconnu] --> Z1([Attente d'association par RH])
  F -- oui --> H[Créer AttendanceEvent en UTC]
  H --> I[Recalculer la journée]
  I --> J{Anomalie ?}
  J -- oui --> K[Créer AttendanceAnomaly] --> L[RH consulte et corrige via workflow]
  J -- non --> M([Journée calculée])
  L --> I
```

## 5. Mise en service d'un pack pays

**Acteurs** : EX, AP. **Responsabilité** : empêcher qu'une règle non sourcée ou non validée n'alimente une paie réelle.

```mermaid
flowchart TD
  start([Nouveau pays ciblé]) --> A[Créer pack au statut draft]
  A --> B[EX saisit les règles avec source_url]
  B --> C{Toutes les valeurs requises sourcées ?}
  C -- non --> B
  C -- oui --> D[Statut sourced]
  D --> E[EX/relecteur local contrôle sur cas de référence]
  E --> F{Tests de non-régression OK ?}
  F -- non --> B
  F -- oui --> G[Statut validated + reviewed_by/reviewed_at]
  G --> H[AP publie une version avec date d'effet]
  H --> I([Paie activable pour les entreprises de ce pays])
```

## Vérification de cohérence
- Les diagrammes 1 à 4 reprennent les cas d'utilisation de `01` et les séquences de `03` ; les décisions correspondent aux `alt`/`opt` des séquences.
- Le diagramme 3 confirme que la paie dépend des présences et congés **clôturés** (dépendances de `architecture.md` §3).
- Le diagramme 5 applique la règle « ne jamais inventer » : aucun chemin ne mène à la paie sans passage par `validated`.
