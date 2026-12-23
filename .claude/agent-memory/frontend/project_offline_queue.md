---
name: offline-queue-design
description: Why the EcoRise mobile offline log queue is stored and cleared the way it is (apps/client/src/offline), decided in PR 3 on 2026-12-23
metadata:
  type: project
---

The mobile offline queue (PR 3, 2026-12-23) keeps logs in one AES-256-GCM encrypted file in
the app's documents folder, with a random per-device key in expo-secure-store
(AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY). Not secure-store itself: values there should stay ~2 KB
and notes alone can be 500 characters per log. Capped at 50 logs / 256 KB. Web has no queue.

**Why:** the manager asked for secure-store if it fits, else encrypted app-private storage
with a cap, never plain AsyncStorage; the queue is personal data (ADR 0006/0007).

**How to apply:** clear it on any sign-out that follows a signed-in session, except reason
"expired" (kept for the same person; another user id signing in deletes it unread). 4xx on
replay marks the item (no auto retry), 429 stops the round, offline/5xx/401 stop and keep.
Open gaps: opening the app offline (known issue #39), no max age (#40).
Related: [[app-stack-gotchas]]
