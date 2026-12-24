#!/bin/bash
set -euo pipefail
# Bash builtins avoid depending on extra utilities in the vendor image.
export KC_DB_PASSWORD="$(< /run/secrets/postgres_password)"
export KC_BOOTSTRAP_ADMIN_PASSWORD="$(< /run/secrets/keycloak_bootstrap_password)"
# Keycloak keeps compressed copies of its styles in its data volume and would go on showing them
# after an upgrade, or after "ragdev brand" has changed the colours.
rm -rf /opt/keycloak/data/tmp/kc-gzip-cache
exec /opt/keycloak/bin/kc.sh start --optimized --import-realm
