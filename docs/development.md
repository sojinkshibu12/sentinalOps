# Day 2 development environment

The repository is named `sentinalOps` on GitHub. Any checkout directory works. The examples use `sentinelops` for the local directory and Kubernetes profile.

## Fresh Ubuntu 24.04 on WSL2

On Windows, run `wsl --list --verbose` in PowerShell. If Ubuntu is missing, run `wsl --install -d Ubuntu-24.04`, restart if prompted and complete the Ubuntu user setup. For an existing WSL1 distribution, run `wsl --set-version Ubuntu-24.04 2` using its actual distribution name.

Enable Docker Desktop's WSL2 engine and integration for that Ubuntu distribution. Start Docker Desktop. Install Postman on Windows or use an existing desktop installation. On native Ubuntu, use a running Docker Engine with Compose and a local Postman or Bruno installation instead.

From Ubuntu Bash, keep the checkout in the Linux filesystem. Skip cloning if already in the repository.

```bash
sudo apt-get update && sudo apt-get install -y git
git clone https://github.com/sojinkshibu12/sentinalOps.git ~/sentinelops
cd ~/sentinelops
bash scripts/setup-ubuntu.sh
```

The setup script targets x86-64. It installs Ubuntu packages with sudo, checks download hashes for Node, Minikube, kubectl and Helm, and prepares a project virtual environment. It leaves Docker and desktop applications to the host. If Docker fails, check `docker info` in this same shell before starting Minikube.

## Daily use

Run from the checkout root in a fresh Bash shell.

```bash
source scripts/activate.sh
scripts/check-env.sh
```

Activation selects OpenJDK 21, Node from `.nvmrc` and the project's `.venv`. Maven uses the selected JAVA_HOME. Close the shell to restore previous defaults. The check script also activates its own subprocess, so it can run independently.

Use `git remote -v` to inspect the remote. For GitHub CLI operations requiring an account, run `gh auth login --hostname github.com --web` and verify with `gh auth status`. Git fetch and push can use a separate credential helper. Never commit credentials.

For API exploration, open the [OpenAPI contract](../contracts/openapi.yaml) in Postman with the referenced JSON schemas in the same folder. The services are still at the design stage.

## Local Kubernetes

Use the project context explicitly to keep your current context unchanged. Allow time for networking to initialize on the first start.

```bash
minikube start -p sentinelops --keep-context --driver=docker --cpus=2 --memory=3072 --kubernetes-version=v1.37.0 --container-runtime=containerd
scripts/check-env.sh --cluster
kubectl --context sentinelops get pods -A
```

Stop the cluster with `minikube stop -p sentinelops` to release CPU and memory. The same start command resumes it. No application workloads are deployed.

## Repository map

| Directory | Purpose |
|---|---|
| `services/metrics-collector` | Telemetry ingestion and publishing |
| `services/anomaly-detection` | Detection rules and evidence |
| `services/incident-service` | Incident API, lifecycle and guidance |
| `services/rca-service` | Reserved for future root cause analysis |
| `frontend` | Operator interface |
| `ml/{datasets,training,evaluation,models}` | Future offline experiments |
| `infrastructure/{docker,kubernetes,helm,terraform}` | Packaging and deployment |
| `monitoring`, `tests`, `.github/workflows` | Observability, integration tests and CI |
| `contracts`, `docs`, `scripts` | Interfaces, design and development utilities |
