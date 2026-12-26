# SentinelOps on Minikube

This lab uses the dedicated `sentinel-lab` profile, Docker driver, Calico and metrics-server. Commands explicitly select the profile or context. The Kubernetes database and Kafka storage start independently of Compose. The lab uses the same local development passwords in `.secrets`. Keep this directory private and retain it across restarts.

## First deployment

Install Docker with Compose v2, Minikube, kubectl, Helm, Bash, OpenSSL and Python 3. Allow space for local image copies and a cluster with four CPUs and 5400 MB of RAM. Prepare the [trusted local model](docker.md#start-locally) first. The local detector image contains this model. Do not push the lab images.

Run from the project root. Stop host development services first if running. The Compose command preserves volumes.

```bash
docker compose --profile stack down
./scripts/kube-up.sh
./scripts/kube-console.sh
```

Leave the port-forward running. Open [SentinelOps](https://127.0.0.1:8443/#login). The lab uses a self-signed 90-day certificate. Check the certificate fingerprint before accepting it locally.

```bash
openssl x509 -in .secrets/lab.crt -noout -fingerprint -sha256
cat .secrets/sentinelops-engineer
```

Choose SentinelOps and sign in as `engineer`. For a fresh installation, sign in as `admin` with the password in `.secrets/sentinelops-admin` to add **Coffee Shop** under Monitored services. Use resource ID `fieldwork-coffee`, JSON metrics and `http://coffee-shop.sentinel-demo:3105/metrics.json`. Skip registration if already listed. Allow at least one 30-second collection interval. An idle shop has little traffic. To browse the internal shop, run the following in another terminal and open [the storefront](http://127.0.0.1:3105).

```bash
kubectl --context sentinel-lab -n sentinel-demo port-forward svc/coffee-shop 3105:3105
```

## Verify

```bash
python3 scripts/check-kube.py
kubectl --context sentinel-lab get pods,pvc,jobs,hpa -A
kubectl --context sentinel-lab top pods -n sentinel-app
helm --kube-context sentinel-lab -n sentinel-app history sentinel
```

The check validates the TLS certificate, anonymous rejection, viewer login, dashboard and live updates. It checks worker access to the shop and RCA, denied shop access to PostgreSQL, and detector readiness. It uses kubectl exec with your local cluster privileges. The app service accounts have no API tokens. CPU metrics can take a few minutes after a rollout.

## Layout and operation

| Namespace | Components |
|---|---|
| sentinel-app | Traefik, frontend, incident API, endpoint worker, Keycloak and Flyway |
| sentinel-data | PostgreSQL, Kafka, role bootstrap and topic creation |
| sentinel-monitoring | Prometheus, Grafana, database and Kafka exporters and collector |
| sentinel-ml | Isolation Forest inference and RCA |
| sentinel-demo | Coffee shop |

The [bootstrap script](../scripts/kube-config.sh) applies restricted namespaces, Secrets and ConfigMaps from the existing infrastructure files. Helm manages workloads, Services, PVC templates, Jobs, service accounts, policies, RBAC and scaling. PostgreSQL, Kafka, Keycloak, Grafana, Prometheus and the collector each retain a separate claim. Startup Jobs retry while dependencies initialize. The API and worker wait for Flyway V5. Update the schema gate when introducing a migration required by a new release.

Traefik uses file-based routing with TLS termination. The console, API and Keycloak share the loopback HTTPS origin. The administrative Keycloak paths are internal. All Services are cluster-internal. Calico restricts movement between workloads and allows DNS. Kubernetes group `sentinel-observers` can read workload status without reading Secrets. Application roles remain in Keycloak.

CPU-based autoscaling targets 70% of requested CPU for the console, incident API and RCA. The collector, detector and worker stay single-instance to protect state and avoid duplicate collection. The [production values](../infrastructure/helm/sentinelops/values-production.yaml) raise minimum replicas to two and enable disruption budgets for the three scalable deployments. Validate the overlay without applying it to the lab.

```bash
chart=infrastructure/helm/sentinelops
helm lint "$chart" -f "$chart/values-production.yaml"
helm template sentinel "$chart" -f "$chart/values-production.yaml" > /tmp/sentinel-production.yaml
```

This overlay covers availability settings only. A public deployment still needs externally managed credentials, trusted certificates, public origin configuration, production Keycloak, protected broker connections, durable replicated data services, backups and multiple nodes. KEDA is optional and is not installed.

## Rollback drill

On the local lab with no other rollout in progress, create a fresh frontend revision, wait for readiness and restore the preceding pod template. This leaves the database schema unchanged.

```bash
k=(kubectl --context sentinel-lab -n sentinel-app)
"${k[@]}" rollout restart deployment/frontend
"${k[@]}" rollout status deployment/frontend --timeout=2m
"${k[@]}" rollout undo deployment/frontend
"${k[@]}" rollout status deployment/frontend --timeout=2m
python3 scripts/check-kube.py
```

## Stop and resume

Stop port-forward terminals with Ctrl+C. Stopping Minikube retains the lab data.

```bash
minikube stop -p sentinel-lab
# Later
minikube start -p sentinel-lab --keep-context
./scripts/kube-console.sh
```

Use `./scripts/kube-up.sh` after rebuilding dependencies or to reconcile manifests. Reusing a local tag alone does not replace running pods. Restart affected workloads after code-only changes, including Traefik after certificate renewal and Keycloak after startup config changes. Existing Keycloak realms retain their imported settings.
