# Infra

- `local/`: the Postgres init script for the Docker Compose setups (databases and logins per service).
- `k8s/`: Kubernetes manifests (Kustomize), with a minikube overlay. See [k8s/README.md](k8s/README.md).

Terraform for cloud infrastructure isn't written yet.
