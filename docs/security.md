# Sécurité

Audit détaillé, constats, corrections et tests : **[security-audit.md](security-audit.md)**. Mécanismes : `architecture.md` (§2, 6, 7, 9, 12).

Principes (vérifiés par des tests, pas seulement déclarés) :
- Le frontend n'est jamais une frontière de sécurité : toute décision est prise par le backend.
- Isolation tenant en échec fermé ; tests d'architecture et d'isolation en CI.
- Sessions serveur (cookie HttpOnly/SameSite, durée absolue), CSRF, Argon2, 2FA TOTP, verrouillage sans énumération.
- RBAC refus par défaut, anti-élévation, hiérarchie, périmètre appliqué.
- CSP à nonce, en-têtes de sécurité, aucun CORS, documentation d'API fermée en production.
- Conteneurs non-root, lecture seule, capacités retirées, Redis authentifié, ports locaux.
- Audit append-only alimenté par l'outbox ; sauvegardes chiffrées avec test de restauration.
- Aucun gabarit biométrique ; argent en `Decimal` (gardes automatiques dans les tests).
- Secrets hors dépôt ; `config.settings.prod` refuse les valeurs d'exemple.
- Conformité (RGPD, lois locales) : à faire valider juridiquement par pays.
