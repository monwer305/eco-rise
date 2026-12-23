# Security memory

Findings that were real here (look for the same shapes):

- Resource exhaustion from a tiny upload: a few-KB PNG decoding to 100 MB, three copies, OOM-kill
  of auth-service (k8s limit 384Mi) = login down for everyone. Ask qa to measure in the container.
- Extra listening ports: SeaweedFS opened S3 gRPC (18333, can rewrite identities), 8181 and 9101
  on all interfaces. Always run `netstat -ltn` inside new containers.
- Database password in logs via eco_common's rollback logging (fixed: URLs masked as `***`).
- Disabled accounts could keep refreshing tokens; leaderboard accepted non-access tokens.
- Anonymous S3 bucket queries (`?uploads`, `?location`) allowed; now an nginx proxy allows only
  GET/HEAD of exact picture keys.
- Dev-only services published on all host interfaces with committed default keys: publish on
  127.0.0.1.
- [Validator messages echo values](validator-messages-echo-values.md) — jsonschema messages quote tokens as Python repr, bypassing redaction
