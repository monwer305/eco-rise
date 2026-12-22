# Product: what EcoRise is for

Read this before designing a feature. It's the "why" behind the [roadmap](roadmap.md).

## Purpose

EcoRise motivates people to keep doing environmentally friendly things by showing them they
are **not alone**, and that **their small contribution matters**.

Doing good alone can feel pointless: one bike ride, one bag of litter, one tree. EcoRise shows
each person the others doing the same thing, and what everyone adds up to together. "You and
214 others biked today. Together that's 3,100 km."

EcoRise is **not** a competition. Points and rankings exist, but they are personal progress,
not the point of the app.

## Principles

1. **Together before against.** Prefer shared goals and collective progress to rankings. A
   global leaderboard makes most people feel they are losing; rankings stay optional and
   scoped to friends or groups.
2. **Small counts.** Every activity is celebrated, never compared. Show impact in real units
   (kg CO₂, litres, trees), and as a share of what everyone did together.
3. **Private by default.** People appear as a number ("214 people") unless they choose to be
   named. Location is coarse and opt-in.
4. **Never shame.** No "you broke your streak", no guilt in notifications; missing a day is
   forgiven.
5. **Logging takes seconds.** A few taps, favourites one tap away; the moment after logging is
   the reward ("you're not alone").

## What this means for design decisions

- **Trust is light.** Nobody has to prove they recycled; proof and review would put people off.
  Simple limits per activity (daily cap, cooldown) keep the shared totals believable, which is
  the only reason they exist. No review queue unless an organisation asks for one.
- **Every activity must reach the shared numbers.** The "together" counters are built from the
  stream of logged activities (activity-service → RabbitMQ → leaderboard/community service), so
  losing an event is a product bug, not just a technical one.
- **Shared content needs moderation.** Once people see each other's photos or words, safety
  matters more than cheating.
- **Notifications bring people together, not nag:** "Your circle just reached 100 trees",
  "12 people cheered your ride".

## Measuring success

Whether people come back and feel connected, not how many points they earn:

- people who log in two or more separate weeks;
- cheers sent and received; people who join a circle;
- an occasional one-question check-in: "Do you feel part of something bigger?"
