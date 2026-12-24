# Kubernetes

Manifests for running all of EcoRise on Kubernetes, with Kustomize (built into `kubectl`).
Tested on minikube; the base has no minikube-specific settings.

```
base/                  every component, no environment values
  postgres.yaml        StatefulSet, one database + login per service (postgres-init.sh)
  redis.yaml           cache / rate limits, no persistence
  seaweedfs.yaml       object storage for profile pictures: SeaweedFS S3 (Deployment + PVC);
                       seaweedfs-start.sh writes the S3 identities from the Secret and creates the bucket;
                       SeaweedFS listens on localhost only, the s3-proxy container (nginx,
                       seaweedfs-s3-proxy.conf) serves 8333; NetworkPolicy seaweedfs-ingress lets
                       only auth-service and the ingress-nginx namespace reach it (needs a CNI
                       that enforces policies: `minikube start --cni=calico`; the default ignores it)
  rabbitmq.yaml        StatefulSet, score events
  mailhog.yaml         catches outgoing email (Service name `smtp`)
  migrations.yaml      one Flyway Job per database
  auth-bootstrap.yaml  Job that creates the super admin (idempotent)
  *-service.yaml       Deployment + Service per backend; api-gateway.yaml the same
  ingress.yaml         everything public goes to the gateway; picture reads under
                       /ecorise-avatars/avatars/ go to SeaweedFS (S3 port); the avatar upload path allows 3m
overlays/minikube/     namespace `ecorise`, `:dev` images loaded locally (never pulled), web session
                       cookie not Secure (the ingress is plain http; ADR 0008)
scripts/secrets.sh     creates the Secrets in the cluster
```

## Running on minikube

Tools: Docker, [minikube](https://minikube.sigs.k8s.io/docs/start/) and
[kubectl](https://kubernetes.io/docs/tasks/tools/) (Kustomize is part of kubectl; no Helm
needed). The cluster takes 4 CPUs and 6 GB of memory.

```bash
make keys          # once: the JWT key pair (if you don't have it yet)
make k8s-start     # minikube profile "ecorise", docker driver, ingress addon
make k8s-up        # build + load images, create Secrets, deploy, wait until ready
make k8s-blackbox  # run every black-box suite through the ingress
make k8s-port-forward   # then use the API at http://localhost:8090
```

After a code change, `make k8s-images k8s-deploy` rebuilds, reloads and restarts the services.
`make k8s-status` shows what's running; `make k8s-delete` removes the namespace with its data
and Secrets; `make k8s-stop` stops the cluster.

The super admin's login is in the `ecorise-app` Secret:

```bash
kubectl -n ecorise get secret ecorise-app -o jsonpath='{.data.SUPER_ADMIN_EMAIL}' | base64 -d
kubectl -n ecorise get secret ecorise-app -o jsonpath='{.data.SUPER_ADMIN_PASSWORD}' | base64 -d
```

## How it starts

1. Postgres creates one database and login per service on its first start, from the
   `ecorise-db` Secret (`postgres-init.sh`; nothing secret is in the manifests).
2. The `migrate-*` Jobs run each service's Flyway migrations, from images that contain
   `services/<svc>/db` (`services/Dockerfile.migrations`).
3. Each backend pod has a `wait-for-schema` init container that waits until `flyway validate`
   passes, so a service never starts on an old schema. The `auth-bootstrap` Job waits the
   same way before creating the super admin.
4. Readiness probes gate traffic (`/health/ready` for auth, which checks its database; `/health`
   for the others). Auth's liveness probe is `/health`, so a database outage never restarts it.

Migrations run as their own step, never at service startup, so several replicas never race
to migrate. Jobs can't be changed once created, so `make k8s-deploy` deletes the finished ones
before applying; running migrations again is a no-op.

## Secrets

`scripts/secrets.sh` creates four Secrets if they don't exist, with random passwords that
are never written to disk:

| Secret | Holds |
| --- | --- |
| `ecorise-db` | Postgres superuser password; name, login and password of each service's database |
| `ecorise-app` | RabbitMQ login, `INTERNAL_SECRET` (activity → leaderboard), super admin email and password |
| `ecorise-storage` | auth-service's S3 key for SeaweedFS, valid for the avatar bucket only (`AVATAR_STORAGE_*`) |
| `jwt-keys` | `private.pem` / `public.pem` from `services/auth-service/keys` (auth mounts both, leaderboard only the public key) |

Existing Secrets are kept, so re-running is safe. To rotate one, delete it and run
`make k8s-secrets` again; database passwords only apply to a new Postgres volume.

## Security

- EcoRise pods run as uid 10001, non-root, read-only root filesystem, no capabilities,
  `RuntimeDefault` seccomp: they pass the "restricted" Pod Security Standard. The namespace
  enforces "baseline" only because the Postgres, RabbitMQ, Redis and MailHog images don't.
- Only the gateway is routed by the ingress; the services and `/internal/...` are unreachable
  from outside. The services trust `X-Forwarded-For` from the gateway; the gateway trusts it
  from the ingress controller, which replaces any value a client sends (checked: a client
  rotating `X-Forwarded-For` still hits the rate limit).

## Not production-ready yet

- Postgres, RabbitMQ and Redis are single pods: use managed services or operators.
- No TLS on the ingress, no NetworkPolicies, no HorizontalPodAutoscaler, no
  PodDisruptionBudgets; MailHog instead of a real mail server.
- Images are built locally; production needs a registry, versioned tags and an overlay that
  points to them (and Secrets from a secret manager instead of `secrets.sh`).
