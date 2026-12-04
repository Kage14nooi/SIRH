#!/usr/bin/env bash
# Vérifie la posture de sécurité de la pile Docker EN COURS D'EXÉCUTION (pas seulement les fichiers).
# Usage : infrastructure/security/verify.sh [http://localhost:8080]   (code de sortie != 0 si un contrôle échoue)
set -uo pipefail
BASE="${1:-http://localhost:8080}"
cd "$(dirname "$0")/../.."
pass=0; fail=0; warn=0
ok()   { echo "  PASS  $1"; pass=$((pass+1)); }
ko()   { echo "  FAIL  $1"; fail=$((fail+1)); }
wr()   { echo "  WARN  $1"; warn=$((warn+1)); }
check(){ if eval "$2"; then ok "$1"; else ko "$1"; fi; }

echo "== Exposition réseau"
check "MySQL non publié sur l'hôte"            '[ -z "$(docker port $(docker compose ps -q mysql) 2>/dev/null)" ]'
check "Redis non publié sur l'hôte"            '[ -z "$(docker port $(docker compose ps -q redis) 2>/dev/null)" ]'
check "Nginx lié à 127.0.0.1 uniquement"       'docker compose port nginx 80 | grep -q "^127.0.0.1:"'
check "Redis exige un mot de passe"            'docker compose exec -T redis redis-cli ping 2>&1 | grep -q NOAUTH'

echo "== Conteneurs"
for svc in backend worker beat; do
  check "$svc ne tourne pas en root"           '[ "$(docker compose exec -T '$svc' id -u | tr -d "\r")" != "0" ]'
done
for svc in backend worker beat frontend nginx redis; do
  cid=$(docker compose ps -q $svc)
  check "$svc : no-new-privileges"             'docker inspect -f "{{.HostConfig.SecurityOpt}}" '$cid' | grep -q no-new-privileges'
  check "$svc : toutes capacités retirées"     'docker inspect -f "{{.HostConfig.CapDrop}}" '$cid' | grep -qi all'
done
for svc in backend worker beat frontend; do
  check "$svc : système de fichiers en lecture seule" '[ "$(docker inspect -f "{{.HostConfig.ReadonlyRootfs}}" $(docker compose ps -q '$svc'))" = "true" ]'
done

echo "== En-têtes HTTP"
H_PAGE=$(curl -sI "$BASE/login"); H_API=$(curl -sI "$BASE/health/")
check "Nginx masque sa version"                '! echo "$H_PAGE" | grep -iE "^server: *nginx/[0-9]"'
check "Page : CSP avec nonce, sans unsafe-inline pour les scripts" 'echo "$H_PAGE" | grep -i "^content-security-policy:" | grep -q "nonce-" && ! echo "$H_PAGE" | grep -i "^content-security-policy:" | grep -qE "script-src[^;]*unsafe-inline"'
check "Page : frame-ancestors none + X-Frame-Options" 'echo "$H_PAGE" | grep -qi "frame-ancestors .none" && echo "$H_PAGE" | grep -qi "^x-frame-options: DENY"'
check "Page : nosniff + Referrer-Policy"       'echo "$H_PAGE" | grep -qi "^x-content-type-options: nosniff" && echo "$H_PAGE" | grep -qi "^referrer-policy:"'
check "API : X-Frame-Options, nosniff"         'echo "$H_API" | grep -qi "^x-frame-options: DENY" && echo "$H_API" | grep -qi "^x-content-type-options: nosniff"'
check "Pas d'en-tête X-Powered-By"             '! echo "$H_PAGE" | grep -qi "^x-powered-by"'

echo "== CORS / accès anonyme"
check "Pré-vol CORS d'une origine tierce : aucun Access-Control-Allow-Origin" '! curl -si -X OPTIONS "$BASE/api/v1/me/" -H "Origin: https://evil.test" -H "Access-Control-Request-Method: GET" | grep -qi "^access-control-allow-origin"'
check "API anonyme : /me refusé"               '[ "$(curl -s -o /dev/null -w "%{http_code}" "$BASE/api/v1/me/")" = "403" ]'
check "API anonyme : /establishments refusé"   '[ "$(curl -s -o /dev/null -w "%{http_code}" "$BASE/api/v1/establishments/")" = "403" ]'
check "API anonyme : /audit refusé"            '[ "$(curl -s -o /dev/null -w "%{http_code}" "$BASE/api/v1/audit/")" = "403" ]'
check "Page protégée : redirection vers /login" '[ "$(curl -s -o /dev/null -w "%{http_code}" "$BASE/users")" = "307" ]'

echo "== Cookies"
JAR=$(mktemp); curl -s -c "$JAR" "$BASE/api/v1/auth/csrf/" >/dev/null
check "Cookie CSRF posé avec SameSite=Lax"     'grep -q csrftoken "$JAR" && curl -sI "$BASE/api/v1/auth/csrf/" | grep -i "^set-cookie: csrftoken" | grep -qi "samesite=lax"'

echo "== Divulgation d'information"
BODY=$(curl -s "$BASE/api/v1/chemin-inexistant/")
if echo "$BODY" | grep -qiE "DEBUG = True|URLconf|Using the URLconf"; then
  wr "DEBUG actif : pages d'erreur détaillées (acceptable en développement UNIQUEMENT ; config.settings.prod l'interdit)"
else ok "Pas de page de debug Django"; fi

echo; echo "Résultat : $pass OK, $fail échec(s), $warn avertissement(s)"
[ "$fail" -eq 0 ]
