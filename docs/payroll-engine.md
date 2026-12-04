# Moteur de paie

Statut : **noyau livré et testé** (calcul, règles versionnées, cycle de vie, API). Il ne remplace pas encore une paie réelle : voir §10 (limites) et §11 (décisions ouvertes). **Aucun taux légal n'est fourni** : les seules valeurs présentes sont des exemples fictifs (pays `ZZ`, devise `XTS`) ou des valeurs de test, partout marquées comme telles.

## 1. Principes
1. **Données contre code** (ADR D5) : taux, plafonds, barèmes, traitement des catégories, paliers d'heures supplémentaires et arrondi sont des *données* d'un jeu de règles versionné. Le code ne contient aucune valeur légale ; une donnée manquante est une erreur, jamais un défaut inventé.
2. **Noyau pur** (`apps/payroll/engine/`) : sans Django ni base, déterministe, testable seul. Mêmes entrées + mêmes règles + même version du moteur ⇒ résultat identique.
3. **Decimal partout**, `float` refusé à l'entrée, arrondi explicite (mode, portée, décimales).
4. **Reproductibilité** : un calcul fige ses entrées, la version et l'empreinte des règles, les paramètres, la trace et le résultat.
5. **Séparation des tâches** : préparer, approuver, payer = trois permissions, trois personnes, imposé par les services *et* par des contraintes de base.
6. **Immuabilité** : historique de calcul append-only ; une exécution approuvée, payée ou close ne se modifie plus ; toute correction est une régularisation sur une période ultérieure.

## 2. Architecture

```mermaid
flowchart LR
  subgraph Données globales - localization
    PK[pack.yml] -->|import_pack, brouillon| RS[(RuleSet + cotisations + plafonds + barèmes)]
    RS -->|relecteur humain, source obligatoire| V[validated, empreinte figée]
  end
  subgraph payroll - par entreprise
    IN[Saisie / futurs modules Contrats, Congés, Présences] --> SN[(Instantané des entrées + SHA-256)]
    SN --> E[[Moteur pur : calculate]]
    V -->|to_engine_data + contrôle d'empreinte| E
    E --> CA[(PayrollCalculation : append-only)]
    E --> PS[(Payslip + PayslipLine)]
  end
  PS --> W[calculate → submit → approve → pay → close]
```

Dépendances : `localization` fournit les règles ; `payroll` les consomme. Le noyau `payroll/engine` n'importe que la bibliothèque standard (importable par `localization` pour valider la forme des règles sans cycle de modèles).

| Fichier | Rôle |
|---|---|
| `engine/types.py` | Entrées, règles, résultats (immuables), analyse et validation (`parse_inputs`), formes canoniques |
| `engine/calculator.py` | Pipeline de calcul |
| `engine/controls.py` | Contrôles après calcul |
| `engine/money.py`, `hashing.py` | Arrondi et empreintes canoniques |
| `localization/models.py`, `services.py`, `pack_import.py` | Jeux de règles, validation, résolution par date, import |
| `payroll/models.py`, `services.py`, `selectors.py`, `views.py` | Persistance, cycle de vie, lectures, API |

## 3. Pipeline de calcul
1. **Taux** : `journalier = base / jours ouvrés` ; `horaire = base / heures normales`.
2. **Gains** : salaire de base, absences non rémunérées (`- journalier × jours`), heures supplémentaires (`heures × horaire × multiplicateur du palier`), primes/indemnités/avantages (`fixed_amount`, `percent_of_base`, `per_hour`, `per_day` : **pas de formule libre**).
3. **Régularisations** : lignes de correction signées (gain ou retenue) qui pointent la ligne d'origine.
4. **Brut** = somme des gains et régularisations de gain.
5. **Assiettes** : somme des lignes dont la *catégorie* est cotisable / imposable **selon le jeu de règles**. Vocabulaire d'assiettes du calculateur : `gross`, `basic_salary`.
6. **Cotisations** : `min(assiette, plafond) × taux`, salariales (négatives sur le net) et patronales (coût employeur).
7. **Impôt** : assiette = imposable − cotisations salariales déductibles ; barème progressif.
8. **Retenues** saisies ; **avantages en nature** : inclus dans le brut et les assiettes, retranchés du net car non versés en espèces.
9. **Totaux** : brut, cotisations, impôt, retenues, net, coût employeur.
10. **Contrôles**, puis **trace** de chaque résultat intermédiaire.

Contrat du barème (à respecter par tout pack) : `impôt = Σ sur les tranches où assiette > borne basse de ((min(assiette, borne haute) − borne basse) × taux + montant fixe)`.

**Arrondi** : `line` = chaque ligne est arrondie à la devise, les totaux en sont la somme exacte ; `total` = les lignes gardent 4 décimales (précision de stockage) et les totaux sont arrondis une fois. Les deux portées sont testées (3 × 33,33 = 99,99 contre 100,00). Modes : `half_up`, `half_even`, `down` (vers zéro), `up` (loin de zéro).

**Contrôles** : identité comptable (net des lignes = net des totaux), net négatif (bloquant), plafond de retenues *seulement si la règle en définit un*, brut nul (avertissement), règles fictives (avertissement). Une erreur bloquante interrompt tout le run (§5).

## 4. Modèle de données

| Table | Contenu clé |
|---|---|
| `rule_set` (global) | pays, version, `valid_from/valid_to`, devise, statut `draft→sourced→validated→deprecated`, `is_fictional`, `payroll_parameters` (JSON sourcé), `rules_checksum`, relecteur |
| `pay_ceiling`, `contribution`, `tax_bracket` | valeurs légales, chacune avec `source_ref` |
| `payroll_period` | période **mensuelle civile** (§10), ouverte/close |
| `payroll_employee_input` | saisie manuelle *temporaire* |
| `payroll_run` | période, **version de règles figée**, simulation, statut, préparateur/approbateur/payeur, idempotence, `version` (verrou optimiste) |
| `payroll_input_snapshot` | entrées figées + empreinte |
| `payroll_calculation` | **historique** : période, salarié, entrées, version et empreinte des règles, version du moteur, paramètres, trace, lignes, totaux, contrôles |
| `payslip`, `payslip_line` | bulletin et lignes (`rule_ref` = règle source ; `regularizes_line` = ligne corrigée) |
| `payroll_payment` | exécution du paiement, une par run, idempotente |
| `payroll_regularization` | correction en attente / appliquée |

Contraintes en base : approbateur ≠ préparateur ; payeur ≠ préparateur et ≠ approbateur, et approbation préalable ; une simulation ne dépasse jamais « calculated » ; un seul run officiel approuvé/payé/clos par période (colonne générée unique) ; une ligne `regularization` pointe obligatoirement sa ligne d'origine, et aucune autre ; un jeu fictif ne peut jamais être validé ; un jeu validé exige source, relecteur, date.

## 5. Cycle de vie

```mermaid
stateDiagram-v2
  [*] --> draft
  draft --> calculated: calculate (tout ou rien)
  calculated --> draft: entrées modifiées
  calculated --> in_review: submit (officiel seulement)
  in_review --> draft: reject (motif obligatoire)
  in_review --> approved: approve (≠ préparateur)
  approved --> paid: pay (≠ préparateur et ≠ approbateur, idempotent)
  paid --> closed: close (période close, immuable)
```

- **Transactions** : chaque transition est un `UPDATE … WHERE statut = attendu AND version = lue` : deux approbations simultanées, une seule gagne. Le calcul est *tout ou rien* : si un salarié échoue, aucun bulletin n'est produit et `error_summary` détaille chaque échec.
- **Intégrité** : à l'approbation et au paiement, le service revérifie les empreintes des entrées, la cohérence bulletin/calcul/lignes et l'empreinte du jeu de règles. Une altération ⇒ 409 `payroll.integrity`.
- **Idempotence** : `Idempotency-Key` obligatoire à la création d'un run et au paiement ; un rejeu ne duplique rien, une clé réutilisée pour une autre requête donne 409.
- **Officiel vs simulation** : une paie officielle exige un jeu `validated`, `payroll_status=validated`, non fictif. Une simulation accepte brouillons et exemples fictifs, ne sort jamais du calcul.

## 6. Règles : ne jamais inventer
- Le fichier `pack.yml` ne produit **jamais** un jeu validé : seul `validate_rule_set` (relecteur humain) le fait, et il exige une source pour le jeu et un `source_ref` par valeur, refuse un jeu fictif, fige l'empreinte.
- Un jeu validé est immuable (garde ORM) ; une altération contournant l'ORM (UPDATE direct) est détectée par l'empreinte au calcul, à l'approbation et au paiement.
- Les 61 packs actuels sont des squelettes sans valeurs : l'import les refuse (« squelette »), donc **la paie est indisponible** pour ces pays, conformément à `regles-metier.md`.
- Pack fictif : `packs/ZZ/pack.yml` (pays `ZZ`, devise `XTS`, codes ISO réservés). Résultats marqués `FICTIONAL_RULES`, utilisables en simulation seulement.
- Le traitement cotisable/imposable d'une catégorie, les paliers d'heures supplémentaires et le nombre de décimales de la devise sont des **paramètres du jeu de règles à sourcer**, jamais déduits.

## 7. Régularisations
Une correction d'une ligne d'une exécution **close** devient une `PayrollRegularization` vers une période **ouverte**. Au calcul de cette période, elle produit une ligne `regularization` (signée) qui pointe la ligne d'origine et entre dans le brut (donc dans les assiettes : cotisations et impôt sont recalculés naturellement). L'original n'est jamais réécrit. Elle est marquée appliquée à l'approbation du run (une seule fois).

## 8. API (`/api/v1/payroll`)
| Méthode | Route | Permission |
|---|---|---|
| GET / POST | `periods/` | `run.read` / `period.manage` |
| GET / POST | `runs/` (POST : `Idempotency-Key`) | `run.read` / `run.prepare` |
| GET | `runs/{id}/` | `run.read` |
| GET / PUT | `runs/{id}/inputs/` | `calculation.read` / `run.prepare` |
| POST | `runs/{id}/calculate/`, `submit/` | `run.prepare` |
| POST | `runs/{id}/approve/`, `reject/` | `run.approve` |
| POST | `runs/{id}/pay/` (`Idempotency-Key`) | `run.pay` |
| POST | `runs/{id}/close/` | `run.close` |
| GET | `runs/{id}/payslips/`, `payslips/{id}/` | `payslip.read` |
| GET | `runs/{id}/employees/{ref}/calculations/` | `calculation.read` |
| POST | `regularizations/` | `run.prepare` |
| GET | `rule-sets/` (métadonnées seulement) | `ruleset.read` |

Erreurs stables : `payroll.invalid_transition` (409), `payroll.separation_of_duties` (403), `payroll.rules_unavailable` (422), `payroll.calculation_failed` (422, détail par salarié), `payroll.integrity` (409), `payroll.idempotency_conflict` (409), `payroll.idempotency_key_required` (400).

## 9. Tests (voir `apps/payroll/tests/`, `apps/localization`)
- **Moteur** (40) : calcul vérifié à la main, plafonds, barème avec montant fixe, heures sup, absences, avantages en nature, arrondis (4 modes, 2 portées), régularisations, entrées/règles invalides (tous les défauts rapportés), reproductibilité et empreintes, **600 cas aléatoires à graine fixe** (déterminisme, identité comptable, absence de `float`).
- **Règles** (12) : import, fictif jamais validable (même par SQL), source/relecteur obligatoires, gel, détection d'altération contournant l'ORM, résolution par date et statut.
- **Services** (33) : parcours complet, séparation des tâches (service **et** base), idempotence, transitions invalides, concurrence, un seul run officiel par période, tout-ou-rien, historique, intégrité, immuabilité, périodes, régularisations.
- **API** (19) : permissions par action, séparation même avec toutes les permissions, isolation inter-tenants (404), idempotence, validation.
- **Mutation** : en cassant volontairement quatre garde-fous (approbateur = préparateur, intégrité à l'approbation, règles non validées en officiel, payeur = approbateur), la suite échoue à chaque fois.
- Les 115 tests payroll/localisation passent aussi contre **MySQL 8.4** (`config.settings.test_mysql`).

## 10. Limites actuelles (honnêtes)
- **Pas de modules amont** : Employés, Contrats, Congés, Présences (phases 2 à 4) n'existent pas. `employee_ref` est un entier sans clé étrangère ; les éléments de paie se **saisissent** via l'API en attendant. Un fournisseur d'entrées remplacera cette saisie ; la FK vers `employee` arrivera avec la phase 2.
- **Mensuel seulement** : plafonds et barèmes sont exprimés par mois ; convertir vers la semaine ou la quinzaine est une règle légale à sourcer, donc refusé.
- **Un seul impôt par jeu** et vocabulaire d'assiettes limité (`gross`, `basic_salary`). Pas de cumuls annuels (impôt à tranches annuelles), de plafonds annuels glissants, de congés payés, de primes proratisées, de charges multi-établissements, ni de multi-devise avec conversion.
- **Calcul synchrone** : adapté à quelques centaines de salariés ; pour des milliers, passer en tâche Celery par salarié (chord) avec `202` + ressource `job`.
- **Paiement = enregistrement** (montant, référence, idempotence) : pas de génération de fichier bancaire ni de rapprochement.
- **PDF des bulletins** et **écritures comptables** (`payroll_journal_entry`) non réalisés.
- **Aucune règle réelle** : aucun pays n'est utilisable en production tant qu'un jeu n'a pas été sourcé et relu par un expert du pays.

## 11. Décisions ouvertes
1. Politique d'arrondi par pays (portée et mode) : donnée à sourcer.
2. Traitement cotisable/imposable de chaque catégorie, paliers d'heures sup. : à sourcer par pays.
3. Périodicités non mensuelles et cumuls annuels : modèle à étendre.
4. Droit d'accès aux montants (`payroll.payslip.read` vs champ `employee.salary.read`) et espace employé.
5. Règle des quatre yeux sur la *validation d'un jeu de règles* (aujourd'hui un seul relecteur).
6. Conservation légale des bulletins et chiffrement des montants au repos (décision §13 de `architecture.md`).
