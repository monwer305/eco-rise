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
| `/ecorise-avatars/avatars/` | SeaweedFS's proxy, a new read-only port (8335, below) | 1 KiB |
| everything else | the web app (nginx, static files) | 1 KiB, set in its nginx |

- The `SameSite=Strict`, `Path=/v1/auth` cookie works unchanged and stays host-only. There are no CORS preflights. `CORS_ALLOW_ORIGINS`
  still lists `https://<host>`, because the CSRF check reads it (ADR 0008).
- The CSP is `'self'` for the API and pictures, so it names no domain and is the same everywhere.
- **The web image works on any domain.** It is built with `EXPO_PUBLIC_API_URL=same-origin`. `api-url.js` accepts that word for web builds
  and `config.ts` turns it into `window.location.origin`; a native bundle refuses it. `check_web_bundle.sh` must change too: it only
  searches for the given text, and the word alone proves nothing. The repository variable with the domain goes away.
- The web nginx serves `index.html` for unknown paths (deep links), sends every header of `docs/frontend-guidelines.md` section 8, and
  `no-store` on `/verify-email` and `/reset-password`.
- **Pictures get their own proxy port.** Today's 8333 passes anything with an `Authorization` header or a signature on to the S3 API. Port
  8335 allows only GET and HEAD of an exact picture key, and refuses `Authorization` headers and query strings. 8333 is for auth-service
  only.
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
  an upgrade first** (0.31.0 or later) in the four services.
- **IPv6:** pods are IPv4 only, so we publish an A record and no AAAA. Phones on IPv6-only networks get through with their provider's
  translation. Dual-stack k3s must be chosen at install; not worth it now.
- **Accepted:** a pod that may call auth-service, or a process on the server, can still forge the address.
- **Proof** (B2b, then on the real server from two networks, and again after each k3s upgrade): client A uses up the login limit for an
  email and gets 429; client B, same email, doesn't. A sending a new `X-Forwarded-For` (also `X-Real-Ip`, `Forwarded`) each time still gets
  429. The audit log shows two different addresses, neither from the pod network.
- Rejected: ServiceLB, because k3s doesn't document what it does to the address and even `externalTrafficPolicy: Local` would need proof on
  each upgrade; host networking for Traefik, because NetworkPolicies can't then tell it from anything else on the server.

### 3. TLS
- Traefik's own ACME client with the HTTP-01 challenge. cert-manager (three more pods to run and upgrade) buys nothing until there is a
  second server.
- `acme.json` is on a small persistent volume, mode 0600 **(verify after a restart)**. Traefik uses the `Recreate` strategy: one instance
  owns that file and the two ports.
- Two resolvers are configured, `le-staging` and `le`. A new server starts on staging; when that works, the site setting `CERT_RESOLVER`
  changes to `le`. This avoids Let's Encrypt's limits on failed attempts.
- Port 80 only redirects to https and answers the challenge. HSTS starts at one day and becomes `max-age=63072000; includeSubDomains` after
  a week without trouble. No preload.
- Tests without a domain use Pebble, a local ACME server, with its own Traefik config.

### 4. Limits and open ports
- Traefik has no body limit by default. A `buffering` middleware sets the limits above on the gateway and picture routes, as nginx does
  today. Not on the web app: it holds back whole answers too, and the bundle is large. The gateway's own limits (1 MiB, 2.25 MiB for a
  picture) stay and give the proper error body.
- **Slow uploads:** buffering means the gateway sees a request only once it is complete, and Traefik's 60 s `readTimeout` ends slow ones. A
  3 MiB picture needs about 0.4 Mbit/s. An `inFlightReq` middleware allows 50 requests at a time per address.
- Traefik's dashboard and access log stay off: the log would hold addresses and one-time tokens in URLs (`/verify-email?token=`). The web
  image's nginx has no access log for the same reason.
- **The provider's firewall** opens 80/tcp and 443/tcp to everyone on IPv4, and 22/tcp to the owner's address. Everything else is closed on
  IPv4, and all of IPv6, above all 6443 (Kubernetes API), 10250 and 8472. A scan from outside checks both. A firewall on the server isn't
  enough: hostPort traffic can bypass its usual rules. `kubectl` is used on the server.
- SSH: keys only, no root login. The owner updates their address in the provider's console when it changes.

### 5. NetworkPolicies and pods
In the `ecorise` namespace everything is denied both ways, then only this is allowed:

| From | To | Port |
| --- | --- | --- |
| Traefik (`kube-system`, by pod label) | gateway; web; SeaweedFS proxy | 8000; 8080; 8335 |
| gateway | auth, activity, community | 8000 |
| auth | activity, community (deletions) | 8000 |
| activity | auth, community | 8000 |
| community | auth, activity | 8000 |
| auth, activity, community, `migrate-*`, `auth-bootstrap` | Postgres | 5432 |
| auth, activity, community | Redis | 6379 |
| activity, community | RabbitMQ | 5672 |
| auth | SeaweedFS proxy | 8333 |
| auth | internet, without private and link-local ranges and the server's own address (SMTP) | 587, 2525 |
| every pod | cluster DNS | 53 udp and tcp |

- The server itself can always reach its own pods **(verify)**: health probes, backups and checks need that.
- No pod needs S3 egress: backups run on the server (section 13). A managed S3 for pictures, or Sentry, would add 443 for one service.
- **Accepted:** a policy can't name a mail host, so SMTP is open by port; and a hacked pod could leak data slowly through DNS lookups.
- **Pods:** the namespace enforces the "restricted" Pod Security Standard: every pod, also Postgres, RabbitMQ and Redis, runs as non-root
  without capabilities **(verify their volumes)**. No pod gets a service account token.
- **Traefik watches only `ecorise`** **(verify)**. By default it can read every Secret in the cluster. Watching one namespace still leaves
  ours readable, so its role should not include Secrets at all, if it runs without **(verify)**: our certificates come from ACME, not from
  Secrets.
- **Proof:** a test pod reaches nothing: not the internet, not 169.254.169.254, not 6443 or 10250 on the server by any of its addresses. No
  allowed pod reaches those two ports either. The black-box suites pass.

### 6. Images
- Eight images on `ghcr.io`, built by GitHub Actions: four services, three migration images, the web app.
- The tag is the full commit id, for people. **Deployments use the digest**, which can't be moved. Third-party images are pinned by digest
  in the overlay.
- Public images, so the server needs no registry password. Nothing secret is in them: `config.yml` holds dev values only (section 7).
- x86_64 only; ARM is added if the owner picks such a server (emulated builds are slow).
- **Nothing is published until the owner says yes.** Publishing happens only in the manual workflow, behind a `publish` input that is off by
  default (it then only builds). A new package starts private **(verify)**; the owner makes it public by hand, once, and GitHub doesn't let
  that be undone.

### 7. Parameters and secrets
**Settings** are in `/etc/ecorise/site.env` on the server (root, 0600): host, certificate resolver, SMTP host, port and sender, super admin
email. The repo has `site.env.example` with `example.org`. The deploy script copies the manifests to a temporary folder, adds `site.env` and
the image digests, and Kustomize fills in a ConfigMap, the Ingress host and the URLs. Traefik's `HelmChartConfig` has no parameters and is
applied separately, once per install or k3s upgrade (an overlay's `namespace:` would move it out of `kube-system`).

**The images' `config.yml` has loose dev values** that today's manifests don't override: 50 logins a minute, 1000 submissions per 6000
seconds. The overlay sets `RATE_LIMIT_LOGIN_REQUESTS=5`, and `RATE_LIMIT_SUBMISSION_PER_MINUTE=30` with
`RATE_LIMIT_SUBMISSION_WINDOW_SECONDS=60`. `REFRESH_COOKIE_SECURE` stays true and `CIRCLES_ENABLED` false.

**A production switch** (a setting, on in the overlay) makes a service refuse to start with an empty or committed `INTERNAL_SECRET`, loose
limits, an insecure cookie, or an empty invite code once that exists. `auth-bootstrap` checks the admin password: it is the only one that
uses it, so auth-service doesn't have to hold it.

**Secrets** are made on the server by `secrets.sh`, extended for production: it makes a **new** JWT key pair in memory (`/run`), stores it
in the cluster and deletes the files. The keys in git history (known issue 5) are never used.  SMTP credentials are typed in, not passed as
arguments.

| Secret | How to rotate | What people notice |
| --- | --- | --- |
| JWT keys | replace the Secret, restart auth and community | everyone signs in again; unused email links stop working |
| `INTERNAL_SECRET` | replace, restart auth, activity, community together | nothing; outboxes retry |
| Database or RabbitMQ password | change it there (`ALTER ROLE`, `rabbitmqctl change_password`), then the Secret, restart its users | seconds of errors |
| Picture storage key | Secret, restart SeaweedFS and auth | pictures away for under a minute |
| SMTP password, backup bucket key | new one at the provider, on the server (restart auth for SMTP), revoke the old one | nothing |
| `age` backup key | new public key on the server; keep the old private key until its backups expire | nothing |

Rotate after a suspected leak, not on a calendar; after a break-in, all of them. k3s starts with `secrets-encryption: true`. That protects a
copied cluster database, not a stolen server: the key is on the same disk.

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
  (known issue 63): fix that first.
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

- **Recommended, the smallest safe option: one invite code,** generated (at least 128 bits), in a Secret as `REGISTRATION_INVITE_CODE`.
  Registering then needs `invite_code` (new and optional in `/v1`, so not breaking). A wrong or missing code gives the generic 400, compared
  in constant time, before the email is looked up; a limit per address counts every attempt. The invite link carries the code after `#`, so
  it reaches no server log, and the app removes it from the address bar and never sends it to error tracking. Changing the code closes the
  door. Weak points: a code can be passed on, and whoever has it can learn that an email has an account (409).
- **Alternative: a list of invited emails.** Tighter, but it stores addresses of people who haven't agreed to anything, needs export and
  deletion (ADR 0007), and is work for each invitation.
- Rejected: a password on the whole site (Basic auth). It uses the same `Authorization` header as our tokens.

**Until this is built, port 443 is open to the owner's address only.** Port 80 has to be open to get a certificate. The uptime check starts
when 443 opens to everyone.

### 12. Monitoring
Prometheus, Alertmanager and Grafana need memory and care we can't spare. Instead, two outside services:

1. **Uptime check:** opens `https://<host>/health/ready` every 5 minutes and watches the certificate's expiry.
2. **Heartbeat ("dead man's switch"):** a systemd timer on the server runs `ecorise-check` every 10 minutes and calls a secret URL only when
   everything is fine. No call for 30 minutes: the service emails the owner. So a dead server, a broken script and a real problem all raise
   the alarm.

It fails on the conditions of `AwardsStuckInOutbox`, `AccountDeletionsStuck`, `ScoreEventsDeadLettered`, `LeaderboardConsumerDown` and
`ServiceDown`, with the same limits as today's alerts. New: disk over 80% full, last good backup older than 26 hours, last good run of the
deletion-list timer older than 30 minutes, more pod restarts than at the last run (kept in a state file), an email that failed in the last
hour (from the logs, so lost if the pod was replaced). **Not checked:** `HighServerErrorRate`, and `CircleReportsOpen` while circles are
off.

It reads the pods' metrics ports through `kubectl`; a missing value is a failure. It sends only the names of failed checks.

### 13. Backups
**Each night** a systemd timer on the server runs `ecorise-backup`, as root. (A CronJob would need one more image, a secret in the cluster
and S3 egress.)

1. `pg_dump -Fc` inside the Postgres pod (so the version always matches): activity, then community, then auth.
2. The pictures, copied through the S3 API, never from SeaweedFS's live files.
3. The **deletion list**: ids and times from `deleted_users` (activity and community) and `account_deletions` (auth).
4. Everything is encrypted with `age` as it is written, and only then uploaded to any S3 storage.

- **Encryption key:** the server has only the `age` public key. The owner keeps the private key in a password manager and one offline copy.
  **If it is lost, the backups are worthless.**
- **Bucket:** versioning **and** object lock, held at least as long as the expiry below; a provider without both is out. The server's key
  can only add files: no delete, lifecycle, versioning or lock rights. Versioning matters because "add" can also overwrite.
- **Expiry,** set by prefix: `backups/` after 14 days, `deletions/` after 30, replaced versions one day later. Expiry runs once a day, so a
  backup is really gone after at most 17 days if the provider is on time (14, 1 for the version, 2 for rounding), a list after 33. The
  privacy text should promise **21 days**. No disk snapshots at the server's provider: they would need the same promise.
- **Consistency:** each dump is exact, with seconds between them. A lost award is sent again (step 6). Points for a log made between two
  dumps can stay without the log. A picture replaced in between is missing, and the restore clears its URL.

**A restore brings deleted people back.** The databases' own records of a deletion are as old as the backup. So a **separate timer** uploads
the whole deletion list within 10 minutes of a change, encrypted, under a new name, and at least nightly. It holds only bare ids. Never
restore a backup older than the oldest list kept.

`age` encrypts but **doesn't prove who wrote a file**: a hacked server could upload false backups or lists. A restore joins **all** lists
kept, so one empty or shortened list hides nobody, and shows the counts and asks before it deletes anyone. After a break-in, use only
backups stored before it. Lists stored later are shown apart and the owner decides: they can be forged, but they can also hold the only
trace of a real deletion.

Restore, always with the site closed (public routes removed, timers stopped):

1. If the old database can still be read, add a fresh deletion list from it.
2. Install k3s and new secrets if the server is gone. No secret has to come from a backup.
3. The owner decrypts the files on their own computer and copies them over SSH. The private key never goes to the server.
4. Restore each dump into an empty database **as that service's own role**, never as superuser. Empty the score queue, put the pictures
   back, run the migrations. Start everything except the public routes.
5. Apply the joined list with a small auth-service command: for each id it does what `DELETE /v1/users/me` does, and queues the deletion
   everywhere **even if the account is already gone**; a row already waiting is kept. Wait until the table `account_deletions` is empty (its
   metric lags behind).
6. Queue the awards of the two days before the backup again. Delivered awards are no longer in the outbox, so a script (B3b) rebuilds them
   from `user_activities`; `event_id` makes repeats harmless.
7. **Other things went back too:** disabled accounts, removed admin roles, changed passwords, removed pictures, people who stopped being
   public. So revoke all refresh tokens and **set everyone to anonymous** (ADR 0006); the owner disables accounts and removes roles again,
   and checks the list of super admins. After a break-in also rotate every secret and make everyone reset their password.
8. Check, open the site, and tell people what was lost and what went back. Delete the decrypted files, also after a drill.

**In plain words:** we can lose up to a day of logs and new accounts. How long a restore takes is not known until the drill has measured it.
The owner has a day job, so expect the same evening or the next day, not minutes. If the whole server dies, a deletion from its last 10
minutes can come back, and nobody can know whose: the message in step 8 asks people to delete again.

**Tested** in B3b, before the first invitation and then twice a year, on a throwaway cluster: create people, back up, delete one, make one
anonymous, remove an admin, restore. The deleted person is gone from all three databases and storage, the admin role is caught in step 7,
and an empty or forged list is noticed.

### 14. Deploying

The owner starts each release on the server, and **the server pulls it**: GitHub has no access to the server at all. Rejected: SSH from
GitHub Actions (GitHub would hold a key, and port 22 would be open to its addresses), and a self-hosted runner (code from a public repo's
workflows could run on the server).

1. The owner starts the **Release** workflow on `develop`. The existing gate (CI and black-box suites passed for this commit) comes first,
   then it builds the images. With `publish` on, a separate job in a protected environment (only `develop`, the owner approves) pushes them,
   signs a build provenance attestation for each digest, and creates an immutable GitHub release with the commit, the digests and the
   attestations. Only that job's token can write. Actions are pinned by commit and checkouts use `persist-credentials: false`.
2. On the server the owner runs `ecorise-deploy <commit>`. It refuses a commit that isn't in the history of `origin/develop`, and any digest
   whose attestation doesn't name this repo, `release.yml`, `develop` and this commit. It checks with `cosign` and the attestation files
   from the release, which should need no GitHub login **(verify)**.
3. It shows what will change. The installed deploy script is only replaced after showing its diff and asking.
4. It makes a backup if there are new migrations, then goes in order: Postgres, Redis, RabbitMQ and SeaweedFS; the three migration Jobs one
   at a time; `auth-bootstrap` (creates the super admin); then community, activity, auth, gateway, web, waiting for each. If a migration
   fails, it stops and the old services keep running.
5. It checks `https://<host>/health/ready` and that the web app loads. If a service isn't ready within 5 minutes, it puts the previous
   digests back and says so.

**Rollback** means running `ecorise-deploy <previous commit> --rollback`: older code on the **newer** schema. Migrations only go forward. So
each one must also work with the previous release's code: add first, remove a release later (reviewers check). Otherwise we fix forward.
Restoring a backup loses data: last resort.

### 15. Work, in order
| PR (about 400 changed lines, lock files not counted) | Contents | What it proves on a throwaway k3s cluster |
| --- | --- | --- |
| B1 | uvicorn upgrade in the four services; the production switch | tests only: a network is trusted, a forged header is not; dev values stop the start |
| B2a | `same-origin` web builds, web image with its nginx config | the same image works on two host names, with the CSP on |
| B2b | base split, production overlay, Traefik config, picture port, TLS, limits, site settings, secrets | certificate from Pebble, section 2 proof, limits (413), black-box suites |
| B2c | NetworkPolicies, Pod Security, resources, storage class, Postgres settings | section 5 proof, memory during an update, data survives a deleted claim |
| B3a | auth-service command that applies a deletion list | tests: known, unknown and repeated ids |
| B3b | `ecorise-backup`, deletion-list timer, restore script, re-queue of awards | the full drill of section 13, with a local S3 |
| B4a | Release workflow builds and publishes images | a run with `publish` off: builds, publishes nothing; attestations need the first real publish |
| B4b | `ecorise-deploy`, `ecorise-check` | good release, refused commit and digest, failing migration, failing rollout, rollback, each failed check |
| B5 | step by step guide: buy, install, first deploy, invite, rotate, upgrade, restore | someone follows it on an empty machine |

Separately, **before the first invitation:** the invite code (section 11), known issue 63, and 67 with a limit per address on login and
register. Worth doing early too: 65. The others among 62-71 can wait at this size.

The throwaway cluster is k3s in a container (not k3d: its own load balancer hides client addresses), with two client containers beside it.
The black-box suites need unverified logins and loose limits, so they run there with a **test-only patch**, never in the production overlay;
the production values get their own test steps. The provider's firewall, a real certificate, email and real client addresses can only be
checked on the server: the guide does.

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
| S3 storage for backups | another provider than the server's, with versioning and object lock |
| GitHub settings: protected environment, immutable releases | yes, free for a public repo |
| **Publishing the images publicly, which can't be undone** | yes: the code is public already |
| **How people are invited** (section 11) | one invite code |
| Deleted data stays in encrypted backups for up to 21 days | yes, and say it in the privacy text |
| After a restore everyone is anonymous again | yes |
| Privacy text and contact address before the first invitation | needed: the servers' and providers' places depend on the choices above |
