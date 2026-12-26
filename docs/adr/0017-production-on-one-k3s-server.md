# 0017. Run production on one k3s server

- **Status:** Accepted
- **Date:** 2026-12-26

## Context
We want an invited web beta: 20-50 people, circles off, lowest cost, little upkeep, run by one person with a day job. **The owner chose**
k3s, one server and the lowest cost. The plan is 4 vCPU, 8 GB of memory, x86_64. Nothing is bought yet, so the domain, server and providers
are parameters. The repo is public: no secret, server address or personal detail goes in it or in workflow output.

`infra/k8s` runs on minikube only: no TLS, almost no NetworkPolicies, MailHog for email, local images, and routing for ingress-nginx, which
was archived in March 2026 and gets no more security fixes. k3s (v1.37.4+k3s1 today) comes with Traefik (v3.8.1), storage on the local disk
and enforced NetworkPolicies.

Facts marked **(verify)** weren't tested here: check them on a throwaway cluster before building on them.

## Decision

### 1. One host
Everything is on one host, `https://<host>`:

| Path | Goes to | Body limit |
| --- | --- | --- |
| `/v1/users/me/avatar` (exact) | gateway | 3 MiB |
| `/v1` | gateway | 1 MiB |
| `/health/ready` (exact) | gateway, for the outside uptime check | 1 KiB |
| `/ecorise-avatars/avatars/` | SeaweedFS's proxy | 1 KiB |
| everything else | the web app (nginx, static files) | 1 KiB, set in its nginx |

- The `SameSite=Strict`, `Path=/v1/auth` cookie works unchanged and stays host-only. There are no CORS preflights. `CORS_ALLOW_ORIGINS`
  still lists `https://<host>`, because the CSRF check reads it (ADR 0008).
- The CSP is `'self'` for the API and pictures, so it names no domain and is the same everywhere.
- **The web image works on any domain.** It is built with `EXPO_PUBLIC_API_URL=same-origin`, a new value for web production builds that
  means "the page's own origin". `api-url.js` accepts exactly that word; mobile builds still need an https URL. The repository variable with
  the domain goes away.
- Rejected: `app.` and `api.` subdomains. They need CORS, a CSP and a bundle per domain, for no gain here.

Routing uses standard `Ingress` objects plus Traefik `Middleware`s: the host is then a plain field for Kustomize to fill in. `ingress.yaml`
and `mailhog.yaml` move from the base to the minikube overlay, which keeps ingress-nginx for now (local only).

### 2. Client address
ServiceLB is switched off (`disable: [servicelb]`). Traefik takes ports 80 and 443 with **hostPort**, and its Service becomes `ClusterIP`.

| Hop | What it sees | What it trusts |
| --- | --- | --- |
| Client to server | the client's address | - |
| hostPort to Traefik | the same address: only the destination is rewritten **(verify)** | - |
| Traefik to gateway | connection from a pod, `X-Forwarded-For: <client>` | no forwarded headers from clients (its default): it replaces them |
| Gateway to services | connection from a pod, `X-Forwarded-For: <client>`, one value | gateway: the pod network only |
| Services | the client's address in login limits and the audit log | the pod network only |

- `FORWARDED_ALLOW_IPS` becomes the pod network (`10.42.0.0/16`), not `*`. **Our uvicorn (0.29) only compares exact addresses, so this needs
  an upgrade first** (0.31 or later **(verify)**) in the four services. Until then `*` is acceptable only with the policies in section 5:
  only Traefik can reach the gateway.
- **IPv6:** pods are IPv4 only, so we publish an A record and no AAAA. Phones on IPv6-only networks get through with their provider's
  translation. Dual-stack k3s must be chosen at install; not worth it now.
- **Proof** (B2, repeated on the real server from two networks): client A uses up the login limit for an email and gets 429; client B, same
  email, doesn't. A sending a new `X-Forwarded-For` (also `X-Real-Ip`, `Forwarded`) each time still gets 429. The audit log shows two
  different addresses, neither from the pod network.
- Rejected: ServiceLB, because k3s doesn't document what it does to the address and even `externalTrafficPolicy: Local` would need proof on
  each upgrade; host networking for Traefik, because NetworkPolicies can't then tell it from anything else on the server.

### 3. TLS
- Traefik's own ACME client with the HTTP-01 challenge. We have one Traefik and will keep one, so cert-manager (three more pods to run and
  upgrade) buys nothing until there is a second server.
- `acme.json` is on a small persistent volume, mode 0600 **(verify after a restart)**. Traefik uses the `Recreate` strategy: one instance
  owns that file and the two ports.
- Two resolvers are configured, `le-staging` and `le`. A new server starts on staging; when that works, the site setting `CERT_RESOLVER`
  changes to `le`. This avoids Let's Encrypt's limits on failed attempts.
- Port 80 only redirects to https and answers the challenge. HSTS starts at one day and becomes `max-age=63072000; includeSubDomains` after
  a week without trouble. No preload.
- **Test without a domain:** Pebble (a local ACME server) in the throwaway cluster, with its own Traefik config.

### 4. Limits and open ports
- Traefik has no body limit by default. A `buffering` middleware sets the limits above on the gateway and picture routes, as nginx does
  today. Not on the web app: it holds back whole answers too, and the bundle is large. The gateway's own limits (1 MiB, 2.25 MiB for a
  picture) stay and give the proper error body.
- **Slow uploads:** buffering means the gateway sees a request only once it is complete, and Traefik's 60 s `readTimeout` ends slow ones. A
  3 MiB picture needs about 0.4 Mbit/s. An `inFlightReq` middleware allows 50 requests at a time per address.
- Traefik's dashboard and access log stay off: the log would hold addresses and one-time tokens in URLs (`/verify-email?token=`). The web
  image's nginx has no access log for the same reason.
- **The provider's firewall** allows 80/tcp and 443/tcp from everywhere, on IPv4 only, and 22/tcp from the owner's address only. All else is
  closed, above all 6443 (Kubernetes API), 10250 and 8472. A firewall on the server isn't enough: hostPort traffic can bypass its usual
  rules. `kubectl` is used on the server.
- SSH: keys only, no root login. The owner updates their address in the provider's console when it changes.

### 5. NetworkPolicies
In the `ecorise` namespace everything is denied both ways, then only this is allowed:

| From | To | Port |
| --- | --- | --- |
| Traefik (`kube-system`, by pod label) | gateway; web; SeaweedFS proxy | 8000; 8080; 8333 |
| gateway | auth, activity, community | 8000 |
| auth | activity, community (deletions) | 8000 |
| activity | auth, community | 8000 |
| community | auth, activity | 8000 |
| auth, activity, community, `migrate-*`, `auth-bootstrap` | Postgres | 5432 |
| auth, activity, community | Redis | 6379 |
| activity, community | RabbitMQ | 5672 |
| auth | SeaweedFS proxy | 8333 |
| auth | internet, without private and link-local ranges (SMTP) | 587, 2525 |
| every pod | cluster DNS | 53 udp and tcp |

- The server itself can always reach its own pods **(verify)**: health probes, backups and checks need that.
- No pod needs S3 egress: backups run on the server (section 13). If pictures move to a managed S3, or Sentry is switched on, that adds 443
  for the one service.
- A policy can't name a mail host, only addresses, so SMTP is open by port.
- **Proof:** a test pod in the namespace reaches nothing, not even the cloud's 169.254.169.254; the black-box suites pass.

### 6. Images
- Eight images on `ghcr.io`, built by GitHub Actions: four services, three migration images, the web app.
- The tag is the full commit id, for people. **Deployments use the digest**, which can't be moved. Third-party images are pinned by digest
  in the overlay.
- Public images, so the server needs no registry password. Nothing secret is in them: `config.yml` holds dev values only, and the overlay
  overrides every one of them that matters.
- x86_64 only. ARM can be cheaper, but emulated builds are slow; add it if the owner picks such a server.
- **Nothing is published until the owner says yes.** Publishing happens only in the manual workflow, behind a `publish` input that is off by
  default (it then only builds). A new package starts private **(verify)**; the owner makes it public by hand, once, and GitHub doesn't let
  that be undone.

### 7. Parameters and secrets
**Settings** are in `/etc/ecorise/site.env` on the server (root, 0600): host, certificate resolver, SMTP host, port and sender, super admin
email. The repo has `site.env.example` with `example.org`. The deploy script copies the manifests to a temporary folder, adds `site.env` and
the image digests, and Kustomize fills in a ConfigMap, the Ingress host and the URLs. Traefik's `HelmChartConfig` has no parameters and is
applied separately, once per install or k3s upgrade (an overlay's `namespace:` would move it out of `kube-system`).

`REFRESH_COOKIE_SECURE` stays true and `CIRCLES_ENABLED` false. The overlay must also set `RATE_LIMIT_LOGIN_REQUESTS=5` and a real
submission limit: **the images' `config.yml` has loose dev values** (50 logins, 1000 submissions) that the current manifests don't override.

**Secrets** are made on the server by `secrets.sh`, extended for production: it makes a **new** JWT key pair in memory (`/run`), stores it
in the cluster and deletes the files. The keys in git history (known issue 5) are never used. SMTP credentials are typed in, never passed as
arguments.

| Secret | How to rotate | What people notice |
| --- | --- | --- |
| JWT keys | replace the Secret, restart auth and community | everyone signs in again; unused email links stop working |
| `INTERNAL_SECRET` | replace, restart auth, activity, community together | nothing; outboxes retry |
| Database or RabbitMQ password | change it there (`ALTER ROLE`, `rabbitmqctl change_password`), then the Secret, restart its users | seconds of errors |
| Picture storage key | Secret, restart SeaweedFS and auth | pictures away for under a minute |
| SMTP password, backup bucket key | new one at the provider, on the server (restart auth for SMTP), revoke the old one | nothing |
| `age` backup key | new public key on the server; keep the old private key until its backups expire | nothing |

Rotate after a suspected leak, not on a calendar. k3s starts with `secrets-encryption: true`. That protects a copied cluster database, not a
stolen server: the key is on the same disk.

### 8. Memory and CPU
Idle use measured on the dev machine: gateway 65 MiB, community 78, activity 72, auth 101, RabbitMQ 119, Postgres 52, SeaweedFS 120, Redis
2.

| Component | CPU request | Memory request | Memory limit |
| --- | --- | --- | --- |
| Linux, k3s, containerd (reserved, estimate **(verify)**) | 500m | 2048 MiB | - |
| CoreDNS, metrics-server, local-path (k3s defaults) | 200m | 140 MiB | about 300 MiB |
| Traefik | 100m | 128 MiB | 384 MiB |
| Postgres | 250m | 512 MiB | 1024 MiB |
| RabbitMQ | 100m | 256 MiB | 512 MiB |
| Redis (`maxmemory 64mb`, `allkeys-lru`) | 50m | 32 MiB | 128 MiB |
| SeaweedFS and its proxy | 60m | 208 MiB | 576 MiB |
| gateway | 50m | 128 MiB | 384 MiB |
| auth, activity, community, each (the init container sets the request) | 50m | 192 MiB | 384 MiB |
| web (nginx) | 10m | 16 MiB | 64 MiB |
| **Always there** | **about 1.5 CPU** | **about 4.0 GiB** | **about 6.4 GiB** with the reserve |
| One migration, or one service updating | 100m | 256 MiB | 512 MiB |

- An "8 GB" server has about 7.6 GiB. Even with everything at its limit during an update we stay under 7 GiB, because **migrations run one
  after another and services update one at a time**.
- No CPU limits: they slow start-up.
- Postgres: `shared_buffers=256MB`, `effective_cache_size=512MB`, `work_mem=4MB`, `maintenance_work_mem=64MB`, `max_connections=100` (three
  pools of 15, one doubled during an update), `max_parallel_workers_per_gather=0` (parallel queries need more shared memory than a container
  has).

### 9. Data and upgrades
- Volumes are folders on the server's disk (`local-path`). We add a StorageClass with `reclaimPolicy: Retain`: the default deletes the data
  with the claim. Sizes are not enforced.
- **A full disk stops everything:** Postgres refuses writes, RabbitMQ blocks and Kubernetes evicts pods. So: 80 GB of disk, container logs
  capped at 3 x 10 MiB each, the journal at 500 MiB, unused images removed by k3s, and a warning at 80% (section 12).
- **Redis keeps nothing.** A restart resets rate limits and empties caches. But activity-service can't log an activity while Redis is away
  (known issue 63): fix that before inviting people.
- **Upgrades:**

| What | How | How often |
| --- | --- | --- |
| Linux | automatic security updates, reboot at a fixed night hour when needed | by itself |
| k3s | backup, then the installer with the next pinned version, one minor version at a time | monthly look; at once for security fixes |
| Traefik | comes with k3s; repeat the section 2 proof, since chart keys change silently | with k3s |
| Postgres 15 patches | new digest in a normal release | monthly look |
| Postgres to a new major | dump, new volume, restore: the restore drill with a new image | before November 2027 |
| RabbitMQ, Redis, SeaweedFS | new digest; RabbitMQ 3 is old, plan the move to 4 | before a public launch |

### 10. Email
- A transactional mail provider, port 587, STARTTLS and login (`SMTP_USE_TLS` and `SMTP_USE_AUTH` true). Port 465 doesn't work with our
  code.  We don't need port 25, which many servers block. The owner sets SPF, DKIM and DMARC for the sender domain.
- `REQUIRE_VERIFIED_EMAIL=true`: an address nobody confirmed could belong to someone else, and password reset depends on it.
- **When it fails,** `send_email` logs `Failed to send email` and gives up: no retry, and the person sees nothing wrong. They can't log in
  until "send the link again" works. Existing people aren't affected. The check in section 12 counts that log line.

### 11. Invited only (open: the owner decides)
Today anyone who finds the site can register; `ALLOWED_EMAIL_DOMAINS` filters domains, not people.

- **Recommended, the smallest safe option: one invite code.** A setting `REGISTRATION_INVITE_CODE` in a Secret. When it is set, registering
  needs `invite_code` (new and optional in `/v1`, so not breaking). A wrong or missing code gives the generic 400, compared in constant
  time, before the email is looked up, with a limit per address. The app gets a field; an invite link carries the code after `#`, so it
  never reaches a server log. Changing the code closes the door. Weak point: a code can be passed on.
- **Alternative: a list of invited emails.** Tighter, but it stores addresses of people who haven't agreed to anything, needs export and
  deletion (ADR 0007), and is work for each invitation.
- Rejected: a password on the whole site (Basic auth). It uses the same `Authorization` header as our tokens.

**Until this is built, port 443 is open to the owner's address only.** Port 80 has to be open to get a certificate.

### 12. Monitoring
Prometheus, Alertmanager and Grafana need memory and care we can't spare. Instead, two outside services:

1. **Uptime check:** opens `https://<host>/health/ready` every 5 minutes and watches the certificate's expiry.
2. **Heartbeat ("dead man's switch"):** a systemd timer on the server runs `ecorise-check` every 10 minutes and calls a secret URL only when
   everything is fine. No call for 30 minutes: the service emails the owner. So a dead server, a broken script and a real problem all raise
   the alarm.

It fails on the conditions of `AwardsStuckInOutbox`, `AccountDeletionsStuck`, `ScoreEventsDeadLettered`, `LeaderboardConsumerDown` and
`ServiceDown`, with the same limits as today's alerts: lost activities and late deletions still raise an alarm. New: disk over 80% full,
last good backup older than 26 hours, a pod that keeps restarting, an email that failed in the last hour.

It reads the pods' existing metrics ports through `kubectl`; a missing value counts as a failure. It sends only the names of failed checks,
never data. The runbooks in `docs/operations.md` stay valid. Prometheus can come back with a bigger server.

### 13. Backups
**Each night** a systemd timer on the server runs `ecorise-backup`, as root:

1. `pg_dump -Fc` inside the Postgres pod (so the version always matches): activity, then community, then auth.
2. The pictures, copied through the S3 API, never from SeaweedFS's live files.
3. The **deletion list**: ids and times from `deleted_users` (activity and community) and `account_deletions` (auth).
4. Everything is encrypted with `age` as it is written, and only then uploaded to any S3 storage.

Rejected: a CronJob, which needs one more image, a secret in the cluster and S3 egress.

- **Keys:** the server has only the `age` public key. The owner keeps the private key in a password manager and one offline copy. **If it is
  lost, the backups are worthless.** The bucket key can add files but not read or delete them, if the provider offers that; otherwise the
  bucket needs object lock, so a hacked server can't erase them.
- **Expiry:** the bucket deletes backups after **14 days**, old versions included. The privacy text must say that deleted data can stay in
  encrypted backups for up to 15 days.
- **Consistency:** each dump is exact; between them there are seconds. A log whose award was lost in between is repaired by sending recent
  awards again (step 6): `event_id` makes repeats harmless. A picture replaced in between shows as missing, and the restore clears its URL.

**A restore brings deleted people back.** The databases' own records of a deletion are as old as the backup. So the deletion list also
leaves the server **within 10 minutes of a change** (same timer as the checks), encrypted, with a new name each time, and at least nightly. It holds only bare ids. It
is kept 30 days, always longer than any backup. A restore applies the **whole** newest list, not only what is newer than the backup: repeats
do nothing.

Restore, always with the site closed (public routes removed, both timers stopped):

1. If the old database can still be read, take a fresh deletion list from it. Otherwise use the newest uploaded one.
2. Install k3s and new secrets if the server is gone. No secret has to come from a backup.
3. The owner decrypts the files on their own computer and copies them over SSH. The private key never goes to the server.
4. Restore the three databases into empty ones, empty the score queue, put the pictures back, run the migrations. Start everything except
   the public routes.
5. Apply the deletion list with a small auth-service command: for each id it does what `DELETE /v1/users/me` does, and queues the deletion
   everywhere **even if the account is already gone**. Wait until `ecorise_account_deletions_pending` is 0.
6. Queue the awards of the two days before the backup again.
7. Revoke all refresh tokens. **Set everyone to anonymous**: someone may have stopped being public after the backup (ADR 0006). They can
   choose again.
8. Check, open the site, and tell people what was lost.

**In plain words:** we can lose up to a day of logs and new accounts. How long a restore takes is not known until the drill has measured it.
The owner has a day job, so expect the same evening or the next day, not minutes. If the whole server dies, a deletion from its last 10
minutes can come back, and nobody can know whose: the message in step 8 asks people to delete again.

**Tested** in B3, before the first invitation and then twice a year, on a throwaway cluster: create people, back up, delete one, make one
anonymous, restore, and check that the deleted person is gone from all three databases and storage.

### 14. Deploying

| How the release reaches the server | Standing access | |
| --- | --- | --- |
| SSH from GitHub Actions | GitHub holds a key to the server, and 22 is open to GitHub's addresses | rejected |
| Self-hosted runner | code from a public repo's workflows could run on the server | rejected |
| **The server pulls, started by the owner** | none: GitHub can't reach the server | **chosen** |

1. The owner starts the **Release** workflow. The existing gate (CI and black-box suites passed for this commit) comes first. It builds the
   images and, with `publish` on, pushes them and creates a GitHub pre-release with a file listing the commit and the eight digests. The job
   token can write packages and that release, nothing else.
2. The owner logs in to the server and runs `ecorise-deploy <commit>`. It fetches that commit from the public repo, checks that the digest
   file names the same commit, and shows what will change.
3. It makes a backup if there are new migrations, then runs the three migration Jobs, one at a time. If one fails, it stops: the old version
   keeps running.
4. It updates the services one at a time (community, activity, auth, gateway, web), waiting for each to be ready, then checks
   `https://<host>/health/ready` and that the web app loads.
5. If a service isn't ready within 5 minutes, it puts the previous digests back and says so.

**Rollback** means running `ecorise-deploy <previous commit> --rollback`: older code on the **newer** schema. Migrations only go forward. So
each one must work with the previous release's code too: add first, remove a release later. Reviewers check this. If it isn't possible, we
fix forward. Restoring a backup is the last resort, because it loses data.

### 15. Work, in order
| PR (about 400 changed lines, lock files not counted) | Contents | What it proves on a throwaway k3s cluster |
| --- | --- | --- |
| B1 | uvicorn upgrade in the four services; the pod network as `FORWARDED_ALLOW_IPS` works | unit tests only: a network is trusted, a forged header is not |
| B2a | `same-origin` web builds, web image with its nginx config | the same image works on two host names, with the CSP on |
| B2b | base split, production overlay, Traefik config, TLS, limits, site settings, secrets | certificate from Pebble, section 2 proof, limits (413), black-box suites |
| B2c | NetworkPolicies, resources, storage class, Postgres settings | section 5 proof, memory during an update, data survives a deleted claim |
| B3a | auth-service command that applies a deletion list | tests: known, unknown and repeated ids |
| B3b | `ecorise-backup`, restore script, timers | the full drill of section 13, with a local S3 |
| B4a | Release workflow builds and publishes images | a run with `publish` off: builds, publishes nothing |
| B4b | `ecorise-deploy`, `ecorise-check` | good release, failing migration, failing rollout, rollback, each failed check |
| B5 | step by step guide: buy, install, first deploy, invite, rotate, upgrade, restore | someone follows it on an empty machine |

Separately, **before the first invitation:** the invite code (section 11) and known issue 63. Worth doing early too: 65 and 67. The others
among 62-71 can wait at this size.

The throwaway cluster is k3s in a container (not k3d: its own load balancer hides client addresses), with two client containers beside it.
It can't prove the provider's firewall, a real certificate, email delivery or client addresses on the real network. The guide checks those
on the server.

## Consequences

### What this doesn't give
- **No spare.** If the server, its disk or its location fails, EcoRise is down until the owner restores it.
- **Short breaks:** a minute or two for a k3s, Traefik, Postgres or Linux update. Normal releases should have none.
- No point-in-time recovery, no central logs or graphs, no on-call. Alerts wait for the owner to read email.
- No protection from a large traffic attack beyond what the provider offers.

### Open for the owner

| Decision or cost | Our suggestion |
| --- | --- |
| Domain and server (paid), and where the server is | any provider with a firewall in front of the server |
| Mail provider; uptime and heartbeat services | free tiers, if their limits fit 50 people |
| S3 storage for backups | another provider than the server's |
| **Publishing the images publicly, which can't be undone** | yes: the code is public already |
| **How people are invited** (section 11) | one invite code |
| Deleted data stays in backups up to 15 days | yes, and say it in the privacy text |
| After a restore everyone is anonymous again | yes |
| Privacy text and contact address before the first invitation | needed: the servers' and providers' places depend on the choices above |
