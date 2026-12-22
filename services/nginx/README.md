# EcoRise nginx front door

Optional reverse proxy in front of the API gateway: the place for TLS, request size limits and
access logs in a deployment. It routes **only** to the gateway; the backend services are never
exposed through it (their `/internal/...` endpoints must stay internal).

## Routes

| Path | Goes to |
| --- | --- |
| `/api/...` | the gateway, with `/api` stripped: `/api/v1/auth/login` → `/v1/auth/login` |
| `/health` | answered by nginx (liveness); the system's readiness is `/api/health/ready` |
| anything else | `404` |

nginx also:
- sets `X-Forwarded-For` to the connecting client (replacing any value the client sent) and
  `X-Forwarded-Proto`;
- sets `X-Request-ID` to its own `$request_id`, which the gateway reuses and passes on, so one
  id appears in the nginx log, the gateway log and downstream;
- limits request bodies to 1 MB (3 MB for `PUT /api/v1/users/me/avatar`, profile pictures; the
  gateway itself refuses that body above 2.25 MiB) and keeps connections to the gateway open;
- rewrites the web session cookie's path (`proxy_cookie_path /v1/auth /api/v1/auth`): the
  gateway sets `Path=/v1/auth` (ADR 0008), but behind nginx the browser calls `/api/v1/auth/...`
  and would otherwise never send the cookie back. Another prefix needs the same rewrite.

## Running it with the stack

The gateway only trusts `X-Forwarded-For` from addresses in `FORWARDED_ALLOW_IPS` (default
`127.0.0.1`). Give nginx a fixed address and pass it as `GATEWAY_TRUSTED_PROXIES`, otherwise
the gateway sees every user as nginx:

```bash
make stack-up
SUBNET=$(docker network inspect eco-rise_default -f '{{(index .IPAM.Config 0).Subnet}}')
NGINX_IP=${SUBNET%.0/*}.250                        # e.g. 172.19.0.250
GATEWAY_TRUSTED_PROXIES=$NGINX_IP docker compose up -d --wait api-gateway
docker build -t eco-nginx services/nginx
docker run -d --name eco-nginx --network eco-rise_default --ip $NGINX_IP -p 8088:80 eco-nginx
curl http://localhost:8088/api/health/ready
```

In a deployment, publish only nginx (not the gateway) and set the gateway's
`FORWARDED_ALLOW_IPS` to the proxy's address. Never set it to `*` while the gateway can be
reached directly: callers could then forge their address and get around auth's rate limits.
