# Infra memory

- MinIO no longer publishes public images (Docker Hub repo gone, quay.io 401). Storage is
  SeaweedFS `chrislusf/seaweedfs:4.59` behind an nginx proxy that allows anonymous GET/HEAD of
  exact picture keys only.
- SeaweedFS master/volume/filer have no auth: bind them to 127.0.0.1; compose puts seaweedfs on an
  `internal: true` network reachable only by its proxy.
- minikube's default CNI ignores NetworkPolicies (`--cni=calico` to enforce); its ingress is plain
  http, so `REFRESH_COOKIE_SECURE` is false in the minikube overlay.
- The minikube overlay's never-pull patch for Deployments matches nothing (known issue #17).
- The repo Dockerfile is shared by every service: put per-service env (e.g. `MALLOC_ARENA_MAX`)
  in compose and k8s, not the Dockerfile.
- Make keeps the spaces before an inline `# comment` in a variable value (`PORT ?= 8081  # x` is "8081  "): put comments on their own line, and test a target with its defaults, not only with overrides (app-preview, PR after #24).
- `rhysd/actionlint:1.7.7` pulls (flag is `-no-color`); develop's ci.yml already has one SC2086 info at the line-68 `run:` block, so exit 1 there isn't yours.
- Worktrees share the deps project (`name: eco-rise-deps`, fixed `gp_postgres`): never `compose run`/`up` a dep without `--no-deps`/`--no-recreate`, or a differing worktree compose file recreates Postgres and kills others' tests. Make's `flyway` helper does this; only `make deps-up` may recreate.
- CI path filters (ci/path-filters): matrix `include: ${{ fromJSON(...) }}` adds unmatched include entries as new combos, so the changes job emits the full include objects; eco_common's tests cover `contracts/events/`. Parse YAML with a poetry venv python (system python has no yaml).
- Path filters must use `git diff --no-renames -z` and read NUL-separated: renames and quoted odd paths otherwise fail open towards skipping jobs. On /mnt/c, `git update-index --chmod=+x` new scripts (filemode is off).
