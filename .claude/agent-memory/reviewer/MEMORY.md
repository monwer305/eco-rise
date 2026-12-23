# Reviewer memory

Bug patterns that were real in this repo (check for them first):

- Check-then-act races between two requests of the same user (uploads deleting each other's
  objects; limits slipping past) and between a request and a background worker (upload landing
  after account deletion).
- A cleanup that runs on error and undoes the winner's work (refresh 401 clearing the cookie the
  other tab just got).
- Proxies that rewrite paths: a cookie `Path` or URL that no longer matches behind nginx `/api/`.
- Token type not checked (a refresh/verify token accepted as an access token), and `disabled`
  checked in login but not in refresh.
- Logging a whole connection URL (password included) with a traceback on ordinary HTTP errors.
- Exponential backoff without a cap (overflow); outbox rows claimed in one big transaction.
- "Always 204" docs that don't match the body-validation 422 path.
- Contract/schema checkers that silently skip: jsonschema `FormatChecker` ignores `date-time`/`uri`
  unless rfc3339-validator/rfc3987 are installed; contract errors added to an `xfail` step vanish.
- CI gate scripts (e.g. `.github/scripts/*.py`) merged with no unit tests of their pass/fail logic.
- FastAPI `deep_dict_update` assigns (not copies) module-level dicts from `responses=`/`openapi_extra`
  into the spec, so later spec post-processing mutates the shared constants.
