# Biométrie et vie privée : analyse par juridiction

> **Ceci n'est pas un avis juridique.** Synthèse d'ingénierie, rédigée de mémoire de la structure générale de ces textes, **sans consultation des textes en vigueur à la date de lecture**. Chaque point doit être **validé par un juriste local avant tout déploiement** dans le pays concerné, et les références d'articles revérifiées. Niveau de confiance : *élevé* = principe largement établi ; *moyen* = à confirmer ; *faible* = incertain, ou pays dont je ne connais pas le détail. Conformément à `CLAUDE.md`, aucune règle n'est présentée comme sourcée tant qu'elle ne l'est pas.

## 1. Conclusion de conception
Le plus sûr est de **ne pas traiter de donnée biométrique au sens des lois** : le rapprochement a lieu **dans le terminal**, le SIRH ne reçoit qu'un identifiant et une heure. Attention : l'employeur reste en pratique celui qui impose le dispositif ; selon les régimes, le terminal qu'il déploie peut le rendre responsable du traitement biométrique même si le SIRH n'en stocke aucun. Le module réduit le risque côté SIRH mais **ne dispense pas** de l'analyse pour le terminal.

## 2. Panorama (à valider)
| Juridiction | Idée générale | Points d'attention pour un pointage | Confiance |
|---|---|---|---|
| **UE, RGPD** | Les données biométriques servant à identifier une personne de façon unique sont une catégorie particulière (art. 9) : interdites sauf exception ; analyse d'impact (art. 35) probable ; minimisation, limitation de la conservation. | Le consentement d'un salarié est difficile à tenir pour libre (déséquilibre). Certains pays, ou leur autorité, exigent un dispositif alternatif non biométrique, voire restreignent fortement la biométrie au travail. Prévoir une alternative (badge, code). | élevé (principe) ; moyen (détails nationaux) |
| **France** | Cadre CNIL spécifique à la biométrie au travail (règlement type) : finalités limitées, gabarit de préférence sur support individuel. | Contrôle de présence/horaires : réputé difficilement justifiable par la biométrie ; privilégier une alternative. Vérifier le règlement type en vigueur. | moyen |
| **Royaume-Uni, UK GDPR** | Même architecture que le RGPD (catégorie particulière, DPIA). | Alternative proportionnée exigée en pratique par l'autorité. | moyen |
| **Suisse, nLPD** | Données biométriques identifiantes = données sensibles ; analyse d'impact selon le risque. | Proportionnalité stricte au travail. | moyen |
| **États-Unis, Illinois (BIPA)** | Consentement **écrit** préalable, politique de conservation publiée, interdiction de vente ; **droit d'action privé**, risque financier élevé. | À traiter comme le cas le plus risqué : ne pas déployer de biométrie sans analyse locale. | moyen-élevé |
| **États-Unis, autres (Texas, Washington, Californie CCPA/CPRA…)** | Lois d'État hétérogènes : information, consentement ou droits selon l'État. | Régime par État : ne pas généraliser. | faible-moyen |
| **Canada, Québec (loi 25)** | Déclaration/divulgation de certains banques de données biométriques, consentement exprès, évaluation de facteurs relatifs à la vie privée. | À confirmer avant usage. | moyen |
| **Brésil, LGPD** | Donnée biométrique = donnée sensible, bases légales restreintes. | Analyse locale. | moyen |
| **Afrique du Sud, POPIA** | Information biométrique = information personnelle particulière, régime d'autorisation. | Analyse locale. | moyen |
| **Maurice, Data Protection Act 2017** | Données biométriques de catégorie particulière ; obligations d'enregistrement/notification et de sécurité. | Confirmer auprès du bureau de la protection des données. | faible-moyen |
| **Madagascar** | Loi sur la protection des données à caractère personnel existante (pays pilote de la paie) : **je ne connais pas le détail sur la biométrie, ni le rôle de l'autorité de contrôle**. | Obtenir l'avis d'un juriste local avant d'activer la biométrie. | **faible** |

## 3. Ce que le produit garantit (contrôles techniques)
| Exigence usuelle | Contrôle dans le module |
|---|---|
| Minimisation | Aucun gabarit/image : garde de charge utile (lot refusé), projection brute sur liste blanche, test d'architecture sur les champs. |
| Pas d'activation par défaut | `AttendancePolicy.biometric_enabled = False` ; activation = **références obligatoires** à la base légale et à l'analyse d'impact (contrainte de base). |
| Contrôle selon le moyen | `check_method` : un moyen biométrique est refusé ou signalé (`on_privacy_violation = reject|flag`) si la politique ne l'autorise pas. |
| Consentement, quand il est la base retenue | `BiometricConsent` par salarié et moyen, avec référence du justificatif ; retrait **non rétroactif** (les pointages passés restent, les futurs sont traités selon la politique). |
| Limitation de la conservation | `retention_days` **sans valeur par défaut** (NULL = pas de purge) ; purge quotidienne tracée par compteurs. |
| Sécurité | Authentification HMAC par équipement, secrets chiffrés, TLS en production, isolation par entreprise, 2FA sur permissions sensibles. |
| Traçabilité | Journal brut immuable (ORM + base), corrections à quatre yeux, audit de chaque décision. |
| Droit d'alternative | Moyens `card`, `pin`, `manual` pris en charge à égalité : le système ne dépend pas de la biométrie. |

## 4. Choix à arbitrer (décision de l'entreprise, pas du code)
1. **`reject` ou `flag`** quand un terminal envoie un moyen biométrique non autorisé. `flag` (défaut) **conserve** le pointage et crée une anomalie : aucune perte de temps de travail, mais la donnée est traitée malgré l'interdiction. `reject` respecte strictement la politique mais **fait perdre le pointage** (le terminal le rejoue). Un pays strict peut exiger `reject`.
2. **Durée de conservation** par pays (inspection du travail, paie, prescription) : à fixer avec un juriste ; **conflit possible** avec le droit à l'effacement.
3. **Base légale** (consentement, obligation légale, intérêt légitime) : dépend du pays ; le consentement des salariés est fragile.
4. **Rôles** : responsable de traitement (employeur), sous-traitant (éditeur du SIRH), fabricant du terminal : contrats à établir.
5. **Transferts transfrontaliers** : lieu d'hébergement des événements (le SIRH est multi-pays).

## 5. Liste de contrôle avant mise en service dans un pays
- [ ] Avis juridique local sur la biométrie au travail (admissibilité, alternative obligatoire).
- [ ] Analyse d'impact réalisée et référencée (`assessment_ref`) ; base légale (`legal_basis_ref`).
- [ ] Information préalable des salariés ; consentement recueilli si c'est la base retenue.
- [ ] Alternative non biométrique offerte.
- [ ] Rapprochement **sur le terminal** vérifié (aucun gabarit exporté) ; durée et lieu de stockage des gabarits **dans le terminal** documentés.
- [ ] `retention_days` fixé ; `on_privacy_violation` choisi.
- [ ] Contrats : sous-traitance, fabricant ; registre des traitements mis à jour.
- [ ] Procédure de droit d'accès/effacement définie (non automatisée dans le produit, voir `biometric-integration.md` §11).

## 6. Limites
Le SIRH ne peut pas vérifier **ce que fait le terminal** (où il stocke les gabarits, s'il les chiffre). La conformité du terminal relève du choix du matériel et de la configuration, hors de ce dépôt.
