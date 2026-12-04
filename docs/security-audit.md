# Audit de sécurité du SIRH

Références : OWASP ASVS 4.0.3 (V2 authentification, V3 session, V4 contrôle d'accès, V5 validation, V7 journalisation, V8 données, V9 communications, V14 configuration), OWASP Top 10 2021. **Le frontend n'est jamais une frontière de sécurité** : toutes les protections ci-dessous sont côté backend ou infrastructure ; l'interface ne fait que masquer.

## 1. Méthode et limites (lire d'abord)
Audit du code et de la pile réellement exécutée (7 conteneurs), pas d'un document. Trois niveaux de preuve :
- **Vérifié en réel** : constaté sur la pile Docker qui tourne (`infrastructure/security/verify.sh`, Playwright, requêtes).
- **Testé** : test automatisé qui échoue si la protection disparaît.
- **Revue** : constaté à la lecture du code, sans test d'exploitation.

Limites : audit **interne**, mené par l'équipe qui a écrit le code ; ce n'est pas un test d'intrusion indépendant. Pour la plupart des corrections, le test a été écrit **avec** le correctif ; seuls F-01 (429 et IP de Nginx dans l'audit) a été observé en réel **avant** correction. Les modules paie, documents RH, upload et pointage **n'existent pas encore** : ils sont traités en exigences (§5), pas en constats. Le pipeline CI n'a pas été exécuté (pas de GitLab local) ; seul son YAML est validé.

## 2. Synthèse

| ID | Gravité | Constat | Réf. | État |
|---|---|---|---|---|
| F-01 | Haute | Throttle de login partagé par tous les utilisateurs et IP de l'audit = celle de Nginx | A04, A09 · ASVS 2.2.1, 7.1.1 | Corrigé, vérifié en réel |
| F-02 | Haute | Throttle contournable en forgeant `X-Forwarded-For` | A07 · ASVS 2.2.1 | Corrigé, testé |
| F-03 | Moyenne | Énumération de comptes par le verrouillage (403 vs 401) | A07 · ASVS 2.2.1 | Corrigé, testé |
| F-04 | Moyenne | Compteur d'échecs non atomique (verrouillage contournable en parallèle) | A07 · ASVS 2.2.1 | Corrigé, testé |
| F-05 | Moyenne | Code TOTP rejouable sous concurrence | A07 · ASVS 2.8.4 | Corrigé, testé |
| F-06 | Moyenne | Codes de secours : 48 bits, SHA-256 sans clé | A02 · ASVS 2.6, 2.8 | Corrigé, testé |
| F-07 | Haute | Périmètre (self, équipe…) enregistré mais **ignoré** : droits valables sur toute l'entreprise | A01 · ASVS 4.1.1, 4.2.1 | Corrigé, testé |
| F-08 | Haute | Aucune hiérarchie : un gestionnaire d'accès bas niveau peut suspendre/rétrograder un administrateur | A01 · ASVS 4.1.3 | Corrigé, testé |
| F-09 | Moyenne | Pas de durée de vie absolue de session | A07 · ASVS 3.3.2 | Corrigé, testé |
| F-10 | Moyenne | Jetons d'invitation et de reset dans la query string (journaux Nginx, historique, Referer) | A02, A09 · ASVS 8.3.1 | Corrigé, testé |
| F-11 | Moyenne | Aucune configuration de production (DEBUG, HSTS, cookies, secrets d'exemple acceptés), pas de X-Frame-Options | A05 · ASVS 14.1, 14.4 | Corrigé, testé |
| F-12 | Moyenne | Swagger chargé depuis un CDN sur l'origine authentifiée ; documentation d'API exposée | A05, A08 · ASVS 14.2 | Corrigé, testé |
| F-13 | Moyenne | Aucune Content-Security-Policy | A05 · ASVS 14.4.3 | Corrigé, vérifié en réel |
| F-14 | Haute | Conteneur backend en root ; Redis sans mot de passe ; port sur toutes les interfaces ; pas de durcissement | A05 · ASVS 14.1 | Corrigé, vérifié en réel |
| F-15 | Moyenne | DRF 3.16.1 : 5 avis ; dépendances non figées | A06 · ASVS 14.2.1 | Corrigé (DRF 3.18.3 + constraints) |
| F-16 | Basse | Mot de passe de login sans plafond de taille (coût Argon2) | A04 · ASVS 2.1.2 | Corrigé, testé |
| F-17 | Moyenne | Échec définitif de l'outbox (donc perte d'audit) silencieux | A09 · ASVS 7.2 | Corrigé (log ERROR), **alerte à brancher** |
| F-18 | Moyenne | CI = coquille vide, aucune analyse | A06, A08 | Pipeline écrit, **non exécuté** |
| F-19 | Moyenne | Aucune sauvegarde | — | Scripts + test de restauration vérifiés en réel |

Constats **ouverts** : voir §4.

## 3. Détail des constats corrigés
Format : risque · composants · scénario défensif · correction · test.

**F-01 Throttle global et IP erronée.** *Risque* : déni de service sur la connexion et audit sans valeur forensique. *Composants* : `RequestContextMiddleware`, DRF `ScopedRateThrottle`, Nginx. *Scénario* : derrière Nginx, `REMOTE_ADDR` est toujours l'IP du proxy : 10 connexions par minute au total, toutes personnes confondues, puis 429 pour tous. **Observé** : 2 réponses 429 pendant les tests e2e et `172.19.0.8` (Nginx) comme IP de toutes les connexions dans `audit_log`. *Correction* : Nginx **écrase** `X-Forwarded-For` par `$remote_addr` ; `core/net.py::client_ip` et `NUM_PROXIES` n'utilisent que la dernière entrée (celle de notre proxy) et valident que c'est une IP. *Tests* : `TestClientIp`, `test_audit_records_real_client_ip…` ; en réel, un `X-Forwarded-For: 6.6.6.6` forgé est enregistré comme `172.19.0.1` (vraie IP).

**F-02 Contournement du throttle.** *Scénario* : DRF sans `NUM_PROXIES` prend **tout** l'en-tête comme identité ; changer sa partie gauche à chaque requête réinitialise le compteur (bourrage d'identifiants illimité). *Correction* : `NUM_PROXIES=1` et écrasement par Nginx. *Test* : `test_login_throttle_cannot_be_bypassed_by_forging_xff` (5 requêtes aux XFF différents : les 2 dernières sont bloquées ; un autre client réel n'est pas pénalisé).

**F-03 Énumération par verrouillage.** *Scénario* : 5 essais sur un email : `403 verrouillé` révèle que le compte existe, `401` qu'il n'existe pas. *Correction* : les emails inconnus ont le même compteur (cache, clé = hash de l'email) et le même verrouillage. *Tests* : `test_lockout_is_indistinguishable…`, `test_unknown_and_wrong_password_return_identical_bodies`. *Limite* : le verrouillage permet encore de bloquer un compte connu (voir O-09).

**F-04 Compteur non atomique.** *Scénario* : N requêtes parallèles lisent chacune `failed_login_count=0` et écrivent 1 : l'attaquant teste bien plus de N mots de passe. *Correction* : `UPDATE … SET n = n + 1` (expression `F`). *Test* : deux instances « périmées » enregistrent chacune un échec, la base doit afficher 2.

**F-05 Rejeu TOTP concurrent.** *Correction* : `claim_totp_step`, `UPDATE … WHERE totp_last_step < pas` : une seule requête gagne. *Test* : `test_totp_step_can_be_claimed_only_once`.

**F-06 Codes de secours.** *Risque* : un dump de la base permet de tester hors ligne 2^48 codes SHA-256. *Correction* : 80 bits d'entropie, hachage HMAC-SHA256 avec clé serveur. *Test* : format `10-10` hexadécimal, et le hash stocké n'est pas le SHA-256 du code.

**F-07 Périmètre ignoré (BOLA/BFLA latent).** *Risque* : un rôle accordé « à soi-même » ou à un département agit sur toute l'entreprise. Invisible aujourd'hui (tous les endpoints sont globaux), il devient une fuite de données RH dès la phase 2. *Correction* : `effective_permission_codes` ne retient que les accès de périmètre `company` ; les droits restreints passent par `membership_scopes` (à utiliser dans les selectors métier, filtrage dans le SQL). *Test* : `test_scoped_membership_does_not_grant_company_wide_permissions` (403 et `/me` vide).

**F-08 Pas de hiérarchie.** *Scénario* : un utilisateur qui n'a que « gérer les accès » suspend l'unique administrateur (compte pris en otage) ou rétrograde son rôle ; ou vide un rôle puissant. *Correction* : `_assert_outranks` : on ne modifie un accès ou un rôle que si l'on détient déjà toutes ses permissions (`access.hierarchy`). *Tests* : `test_low_privilege_manager_cannot_suspend_or_demote_an_administrator`, `…alter_or_delete_a_more_powerful_role`.

**F-09 Session sans plafond.** *Risque* : `SESSION_SAVE_EVERY_REQUEST` rend la session glissante : une session volée active vit indéfiniment. *Correction* : `AbsoluteSessionMiddleware` (12 h par défaut, `SESSION_ABSOLUTE_SECONDS`). *Test* : `test_session_has_an_absolute_lifetime`.

**F-10 Jetons dans l'URL.** *Correction* : liens `…#token=…` (le fragment n'est pas envoyé au serveur) ; la page lit puis efface le fragment ; format strict `[A-Za-z0-9_-]{16,200}`. *Tests* : `test_email_links_carry_the_token_in_the_url_fragment`, `tokenFromHash` (frontend).

**F-11 Configuration de production.** *Correction* : `config/settings/prod.py` refuse de démarrer avec un secret d'exemple/court, un mot de passe de base faible, `ALLOWED_HOSTS` vide ou `*` ; impose HSTS, `SECURE_PROXY_SSL_HEADER`, cookies `Secure`, `DEBUG=False` ; `XFrameOptionsMiddleware` ajouté. *Tests* : `test_prod_settings_pass_django_deploy_checks` (`check --deploy` sans avertissement), `test_prod_refuses_to_start_with_example_or_weak_secrets` (6 cas). *Note* : la pile Docker de développement garde `DEBUG=True` (avertissement de `verify.sh`).

**F-12 Documentation d'API.** *Correction* : `/schema/` et `/docs/` répondent 404 sauf `ENABLE_API_DOCS=true` (développement). *Test* : `test_api_docs_and_schema_are_off_by_default_in_production`.

**F-13 CSP.** *Correction* : `middleware.ts` pose une CSP avec **nonce par requête** (`script-src 'self' 'nonce-…' 'strict-dynamic'`, `connect-src 'self'`, `frame-ancestors 'none'`, `object-src 'none'`). *Vérifié en réel* : l'application s'hydrate et les 15 tests e2e passent sous cette politique ; `verify.sh` contrôle l'en-tête. `style-src` garde `'unsafe-inline'` (styles Radix/Sonner).

**F-14 Conteneurs et réseau.** *Constat initial* : gunicorn en root (visible dans `/root/.gunicorn`), Redis sans authentification, Nginx sur `0.0.0.0`. *Correction* : utilisateur non-root (uid 10001), `no-new-privileges`, `cap_drop: ALL` (capacités minimales rendues à Nginx et Redis, qui basculent d'utilisateur), système de fichiers en lecture seule, Redis `requirepass`, port lié à `127.0.0.1`, MySQL/Redis non publiés, Nginx `server_tokens off` + `limit_req`. *Vérifié en réel* : 35 contrôles de `verify.sh`.

**F-15 Dépendances.** `pip-audit` : DRF 3.16.1 (5 avis) → **3.18.3**. `constraints.txt` fige les versions exactes. `npm audit` production : `postcss` corrigé par surcharge (4 avis → 2).

**F-16 à F-19.** Plafond de 128 caractères sur les mots de passe (test) ; journal `outbox_event_permanently_failed` (test) ; `.gitlab-ci.yml` (lint, tests, gitleaks, bandit, pip-audit, npm audit, hadolint, trivy) ; `infrastructure/backup/` (sauvegarde chiffrée AES-256 + test de restauration dans une base temporaire, vérifié : 6 tables identiques ; une mauvaise phrase de passe échoue et nettoie).

## 4. Constats ouverts (non corrigés)
| ID | Gravité | Constat | Action proposée |
|---|---|---|---|
| O-01 | **Corrigé** | 2FA exigée pour les permissions sensibles (`ENFORCE_2FA_FOR_SENSITIVE`, forcé en production) ; bannière côté interface | Testé (`test_phase1_completion.py`) |
| O-02 | **Corrigé** | Immuabilité de l'audit et de la paie par **triggers MySQL** (refus même pour l'utilisateur SQL applicatif). Reste : séparer l'utilisateur de migrations (DDL) de l'utilisateur applicatif | Testé sur MySQL + vérifié en réel avec l'utilisateur `sirh` |
| O-03 | Moyenne | Clé Fernet **unique et globale**, sans rotation | Décision §13 de `architecture.md` ; `MultiFernet` + champ de version de clé |
| O-04 | Moyenne | Frontend prod : `next-intl` (<4.9.1, redirection ouverte ; non exploitable ici : routage next-intl non utilisé) et `zod` <4.6.6 (mémoire, saisie locale). Dev : `vitest`/`tinypool` **critique** (jamais livré ; `vitest@5` non installable aujourd'hui) | Migrer next-intl 4 et zod 4 (changements majeurs) ; ne pas exécuter vitest sur du code non fiable ; CI bloque dès « high » en prod |
| O-05 | **Corrigé en partie** | Changement de mot de passe connecté et liste/révocation des sessions : faits (testés). Reste : contrôle des mots de passe compromis | Testé |
| O-06 | Basse | `activate_account` active **toutes** les invitations en attente de l'utilisateur, pas seulement celle du jeton | Lier le jeton à un accès précis |
| O-07 | Basse | `issue_token` invalide les invitations en attente d'un utilisateur, y compris celles d'une autre entreprise (déni ciblé) | Jeton par accès (même correctif que O-06) |
| O-08 | Basse | Verrouillage par compte = déni de service ciblé possible | Verrouillage progressif + signal par IP ; alerte |
| O-09 | Moyenne | Secrets en variables d'environnement (visibles par `docker inspect`) ; pas de TLS MySQL/Redis | Coffre / Docker secrets ; TLS internes en production |
| O-10 | Basse | `seed_demo --password` et `create_platform_company --password` exposent le mot de passe (historique, liste de processus) | Lecture interactive ou variable d'environnement |
| O-11 | Basse | Pas de journal des **lectures** sensibles ni d'alerte sur `outbox_event_permanently_failed` | Brancher la supervision |
| O-12 | À vérifier | **Hors projet**, constaté sur cette machine : un conteneur `redis` (image `redis:latest`, sans mot de passe) publié sur `0.0.0.0:6379`, un processus `php` sur `127.0.0.1:8080`, un service sur le port 3306. Aucun n'appartient au SIRH ; je n'y ai pas touché | À examiner par leur propriétaire : un Redis ouvert sur toutes les interfaces est exploitable |

## 5. Couverture des 18 thèmes demandés

| # | Thème | Évaluation | Preuve |
|---|---|---|---|
| 1 | Isolation multi-tenant | Solide (manager en échec fermé, `TenantModel`, 404 hors tenant, tests d'architecture et d'API) ; **F-07 corrigé**. Reste : `bulk_create`/`unscoped` contournent la garde `save()` (règle de revue, voir ci-dessous) | Testé |
| 2 | Authentification | Argon2, verrouillage, TOTP, jetons à usage unique ; F-01 à F-06, F-16 corrigés ; O-01, O-05 ouverts | Testé |
| 3 | Sessions | HttpOnly, SameSite=Lax, serveur (Redis), absolue 12 h (F-09), révocation par changement de mot de passe ; liste/révocation O-05 | Testé |
| 4 | RBAC | Refus par défaut (test CI), anti-élévation, **hiérarchie (F-08)**, périmètre (F-07) | Testé |
| 5 | BOLA/IDOR | Identifiants publics UUID pour les établissements ; ids entiers pour rôles/accès mais toujours filtrés par tenant → 404 | Testé |
| 6 | Injection SQL | ORM exclusivement ; aucune construction `raw/extra/cursor` (test statique) ; charges `' OR '1'='1`… inertes | Testé |
| 7 | XSS | React échappe ; aucune injection HTML ; CSP à nonce (F-13) ; JSON uniquement côté API | Vérifié en réel |
| 8 | CSRF | Imposé sur écritures authentifiées et POST publics, cookie `SameSite=Lax` | Testé |
| 9 | CORS | Aucun en-tête CORS (même domaine, ADR D4), y compris en pré-vol | Testé, vérifié en réel |
| 10 | Upload de fichiers | **Non implémenté.** Exigences avant toute mise en œuvre : liste blanche de types vérifiée par contenu (pas par extension), taille limitée (Nginx : location dédiée), nom aléatoire, stockage privé hors racine web préfixé par tenant, antivirus, URL signées à durée courte, aucun rendu inline de SVG/HTML. Test : fichier polyglotte, `../`, double extension, quota, accès inter-tenant → 404 | À écrire avec le module |
| 11 | Documents RH | **Non implémenté.** Exigences : permission + périmètre + journal de **lecture**, chiffrement au repos, filigrane/expiration des liens, rétention par pays | À écrire |
| 12 | Biométrie | Aucun gabarit stocké (ADR D6). **Garde automatique** : un champ nommé template/fingerprint/iris/embedding… fait échouer la CI. Module `attendance` livré : garde de charge utile (lot refusé), projection brute sur liste blanche, biométrie désactivée par défaut (références légales obligatoires en base), authentification HMAC par équipement. Voir `biometric-integration.md` et `biometric-privacy.md` (analyse juridique à valider localement) | Testé (SQLite + MySQL) |
| 13 | Moteur de paie | Voir `docs/payroll-engine.md` : séparation préparation/approbation/paiement, versionnage, instantanés, Decimal. `float` interdit (test statique) | Conception + garde |
| 14 | Journalisation | Audit immuable (app), outbox, `request_id`, IP réelle (F-01) ; O-02, O-11 ouverts | Testé |
| 15 | Secrets | `.env` ignoré, refus des secrets d'exemple en prod (F-11) ; O-03, O-09, O-10 ouverts | Testé |
| 16 | Sauvegardes | Chiffrées + restauration vérifiée (F-19). À planifier : fréquence, copie hors site, conservation, sauvegarde séparée de la clé Fernet | Vérifié en réel |
| 17 | Dépendances | F-15 corrigé ; O-04 ouvert ; analyses dans la CI | Constaté (pip-audit, npm audit) |
| 18 | Docker et CI/CD | F-14 corrigé et vérifié ; CI écrite (F-18), non exécutée | Vérifié en réel |

**Règle de revue (isolation)** : `bulk_create`, `QuerySet.update` et le manager `unscoped` ne passent pas par la garde de `TenantModel.save()`. Tout usage doit être justifié en revue et couvert par un test d'isolation.

## 6. Reproduire
```
bash infrastructure/security/verify.sh http://localhost:8088      # 35 contrôles sur la pile réelle
docker run … pytest                                               # 117 tests backend (dont tests de sécurité)
npm test && npm run typecheck && npm run lint                     # frontend
playwright test (frontend/e2e)                                    # 15 tests de bout en bout
BACKUP_PASSPHRASE=… infrastructure/backup/backup.sh ; …/restore-check.sh <fichier>
```
