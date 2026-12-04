#!/usr/bin/env bash
# Sauvegarde chiffrée de la base MySQL (cohérente, sans verrou : --single-transaction).
#   BACKUP_PASSPHRASE='…' infrastructure/backup/backup.sh [répertoire de sortie]
# La phrase de passe et FIELD_ENCRYPTION_KEY se conservent SÉPARÉMENT de la sauvegarde (coffre) :
# sans la clé Fernet, les secrets TOTP sauvegardés sont irrécupérables ; avec elle seule, rien n'est lisible.
# Redis n'est pas sauvegardé : sessions jetables ; les évènements métier vivent dans l'outbox (MySQL).
set -euo pipefail
: "${BACKUP_PASSPHRASE:?Définir BACKUP_PASSPHRASE (>= 20 caractères)}"
[ "${#BACKUP_PASSPHRASE}" -ge 20 ] || { echo "BACKUP_PASSPHRASE trop courte" >&2; exit 1; }
cd "$(dirname "$0")/../.."
OUT="${1:-backups}"; mkdir -p "$OUT"; chmod 700 "$OUT"
FILE="$OUT/sirh-$(date -u +%Y%m%dT%H%M%SZ).sql.gz.enc"
umask 077
docker compose exec -T mysql sh -c 'exec mysqldump --single-transaction --routines --triggers --no-tablespaces -uroot -p"$MYSQL_ROOT_PASSWORD" sirh' 2>/dev/null \
  | gzip -9 \
  | openssl enc -aes-256-cbc -pbkdf2 -iter 600000 -salt -pass env:BACKUP_PASSPHRASE -out "$FILE"
sha256sum "$FILE" > "$FILE.sha256"
echo "Sauvegarde : $FILE ($(wc -c < "$FILE") octets)"
