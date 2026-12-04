#!/usr/bin/env bash
# Test de restauration : une sauvegarde jamais restaurée n'est pas une sauvegarde.
#   BACKUP_PASSPHRASE='…' infrastructure/backup/restore-check.sh <fichier .sql.gz.enc>
# Restaure dans une base TEMPORAIRE, compare avec la base réelle, puis la supprime. Ne touche jamais `sirh`.
set -euo pipefail
: "${BACKUP_PASSPHRASE:?Définir BACKUP_PASSPHRASE}"
FILE="${1:?Fichier de sauvegarde requis}"
cd "$(dirname "$0")/../.."
sha256sum -c "$FILE.sha256" >/dev/null || { echo "ÉCHEC : somme de contrôle invalide (fichier altéré ?)"; exit 1; }
TMPDB="sirh_restore_check"
mysql_root() { docker compose exec -T mysql sh -c "exec mysql -uroot -p\"\$MYSQL_ROOT_PASSWORD\" $*" 2>/dev/null; }
cleanup() { mysql_root "-e 'DROP DATABASE IF EXISTS $TMPDB;'" || true; }
trap cleanup EXIT   # la base temporaire disparaît même en cas d'échec (mauvaise phrase de passe, fichier corrompu)
cleanup
mysql_root "-e 'CREATE DATABASE $TMPDB CHARACTER SET utf8mb4;'"
openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -pass env:BACKUP_PASSPHRASE -in "$FILE" | gunzip | mysql_root "$TMPDB"
q() { mysql_root "-N -e \"SELECT COUNT(*) FROM $1.$2\"" | tr -d '\r'; }
status=0
for t in company establishment app_user membership access_role audit_log; do
  a=$(q sirh "$t"); b=$(q "$TMPDB" "$t")
  if [ "$a" = "$b" ]; then echo "  OK  $t : $b lignes"; else echo "  ÉCART $t : base=$a restaurée=$b"; status=1; fi
done
[ "$status" -eq 0 ] && echo "Restauration vérifiée." || echo "ÉCHEC de la vérification."
exit $status
