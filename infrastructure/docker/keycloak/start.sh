#!/bin/bash
set -eu
export KC_BOOTSTRAP_ADMIN_PASSWORD="$(</run/secrets/keycloak-root)"
mkdir -p /opt/keycloak/data/import
for realm in sentinelops sentinelops-lab; do
    suffix=1
    if [[ $realm == sentinelops-lab ]]; then suffix=2; fi
    # Render only public identifiers. Keycloak resolves password placeholders at import.
    for role in ADMIN ENGINEER VIEWER; do
        export "DEMO_${role}_$suffix=$(</run/secrets/$realm-${role,,})"
    done
    template=$(</opt/sentinelops/realm.json)
    template=${template//REALM_NAME/$realm}
    tenant="00000000-0000-4000-8000-00000000000$suffix"
    template=${template//TENANT_UUID/$tenant}
    for role in ADMIN ENGINEER VIEWER; do
        template=${template//DEMO_$role/DEMO_${role}_$suffix}
    done
    printf '%s\n' "$template" > "/opt/keycloak/data/import/$realm-realm.json"
done
exec /opt/keycloak/bin/kc.sh start-dev --import-realm
