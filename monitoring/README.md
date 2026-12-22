# Monitoring

Prometheus, Alertmanager and Grafana for the Docker stack: `make monitoring-up` after
`make stack-up`. How it works, the metrics, and what to do for each alert:
[docs/operations.md](../docs/operations.md).

```
prometheus/prometheus.yml     scrape config (every service on :9000)
prometheus/alerts.yml         alert rules; each says what it means and what to do
prometheus/alerts.test.yml    their unit tests (make monitoring-check, also in CI)
alertmanager/alertmanager.yml where alerts go (locally: MailHog)
grafana/                      datasource + the "EcoRise overview" dashboard, provisioned
```

Changing a rule: update `alerts.test.yml` too and run `make monitoring-check`.
