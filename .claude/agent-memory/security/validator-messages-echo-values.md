---
name: validator-messages-echo-values
description: jsonschema/pydantic error messages embed the offending value as a Python repr, which slips past JSON-key-based redaction (tokens, passwords in test/CI output)
metadata:
  type: project
---

Shape found 2026-12-22 in tests/blackbox/bbt/contract.py: `ValidationError.message` is
`"{'access_token': 'eyJ...'} is not of type 'object'"` (Python repr, single quotes). The
black-box runner's `redact()` only catches known variable values, `Bearer x` and JSON
`"key": "value"`, so tokens not captured into a variable got printed.

**Why:** any checker that reports "what was wrong" tends to quote the value.
**How to apply:** whenever new validation/diff output reaches logs, CI or JUnit, check whether it
quotes instance values; prefer path + validator keyword + type name, or redact JWT-shaped strings.
