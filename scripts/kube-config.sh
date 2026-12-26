#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
mkdir -p .secrets
chmod 700 .secrets
k() { kubectl --context sentinel-lab "$@"; }
k apply -f infrastructure/kubernetes/namespaces.yaml
for n in postgres monitor incident-db grafana keycloak-root sentinelops{,-lab}-{admin,viewer,engineer}; do
    if [[ ! -e .secrets/$n ]]; then
        openssl rand -hex 32 >".secrets/$n"
        # Compose also bind-mounts these under different service UIDs.
        if [[ $n != incident-db ]]; then chmod 0444 ".secrets/$n"; fi
    fi
    test -s ".secrets/$n"
done
if ! openssl x509 -checkend 86400 -noout -in .secrets/lab.crt &>/dev/null; then
    openssl req -x509 -newkey rsa:3072 -nodes -days 90 -subj '/CN=127.0.0.1' \
      -addext 'subjectAltName=IP:127.0.0.1,DNS:localhost' -keyout .secrets/lab.key -out .secrets/lab.crt 2>/dev/null
fi
apply_local() {
    local ns="sentinel-$1"
    shift
    k -n "$ns" create "$@" --dry-run=client -o yaml | k apply --server-side -f -
}
apply_local app secret tls edge-tls --key=.secrets/lab.key --cert=.secrets/lab.crt
apply_local app secret generic keycloak --from-file=.secrets/keycloak-root --from-file=.secrets/sentinelops{,-lab}-{admin,viewer,engineer}
apply_local app secret generic database --from-file=spring.datasource.password=.secrets/incident-db
apply_local data secret generic postgres --from-file=.secrets/postgres --from-file=.secrets/monitor
apply_local data secret generic bootstrap --from-file=.secrets/postgres --from-file=.secrets/incident-db
for n in grafana monitor; do apply_local monitoring secret generic "$n" --from-file=".secrets/$n"; done
tmp=$(mktemp -d)
trap 'rm -f "$tmp/realm.json" "$tmp/provider.yml"; rmdir "$tmp"' EXIT
sed 's,http://127.0.0.1:5173,https://127.0.0.1:8443,g' infrastructure/docker/keycloak/realm.json > "$tmp/realm.json"
sed 's,/etc/sentinelops,/etc/grafana/provisioning/panels,' monitoring/grafana/dashboards/provider.yml > "$tmp/provider.yml"
apply_local app configmap realms --from-file="$tmp/realm.json" --from-file=infrastructure/docker/keycloak/start.sh
apply_local data configmap postgres-init --from-file=infrastructure/docker/postgres/init.sh
apply_local data configmap create-role --from-file=infrastructure/docker/postgres/incident-role.sh
apply_local monitoring configmap scrape --from-file=monitoring/prometheus.yml
apply_local monitoring configmap provisioning --from-file="$tmp/provider.yml" --from-file=monitoring/grafana/datasources/prometheus.yml --from-file=monitoring/overview.json
