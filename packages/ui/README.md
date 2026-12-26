# @ecorise/ui

Design tokens and shared React Native components of the EcoRise app (iOS, Android and web).
The direction (`docs/frontend-guidelines.md` section 4) is **fresh, kind, together** (decided
2026-12-23, replacing "warm, tactile, grounded"): a bright morning outdoors. One lively green,
sky, sun and leaf tints used sparingly for categories and highlights, soft colour fields for
the big moments, rounded shapes, quiet shadows, motion that eases in and settles.

Source only (no build step): Metro and Jest compile it from `src/`.

## Tokens (`src/tokens.ts`)

The only source of colours, type, spacing, radius and motion. `src/tailwind.ts` turns them into
the Tailwind preset NativeWind compiles (Tailwind's own scales are **replaced**, so a class
outside the tokens doesn't exist), and `<ThemeProvider>` publishes the colours as CSS variables
for the system's light or dark scheme. Components that need a raw value use `useTheme()`.

| Token | Class | Light | Dark | Ratio measured |
| --- | --- | --- | --- | --- |
| `surface` | `bg-surface` | `#F6F7F2` (14.30:1) | `#0F1D09` (15.88:1) | text on it |
| `canvasFrom` / `canvasTo` | `Canvas` | `#F6F7F2` (14.30:1) | `#0F1D09` (15.88:1) | text on it (flat: both equal `surface`) |
| `surfaceElevated` | `bg-surface-elevated` | `#FFFFFF` (15.40:1) | `#1E3115` (12.66:1) | text on it |
| `surfaceSunken` | `bg-surface-sunken` | `#ECEFE6` (13.24:1) | `#08120A` (17.31:1) | text on it |
| `borderSubtle` | `border-border-subtle` | `#D5DBCB` | `#2A3D20` | decorative; edges light cards |
| `borderStrong` | `border-border-strong` | `#5E7251` (4.51:1) | `#7A9469` (4.16:1) | worst surface |
| `text` | `text-ink` | `#132A0B` (13.24:1) | `#EEF7E4` (12.66:1) | worst surface |
| `textMuted` | `text-ink-muted` | `#45573A` (6.74:1) | `#B1C3A3` (7.44:1) | worst surface |
| `accent` | `text-accent` | `#2A6410` (6.16:1) | `#AEEB85` (9.98:1) | worst surface |
| `accentSoft` | `bg-accent-soft` | `#E8F7CF` (13.67:1) | `#26401A` (10.41:1) | text on it |
| `softHover` | `bg-soft-hover` | `#BED7A5` (9.86:1) | `#446632` (5.97:1) | text on it, under a pointer |
| `primary` | `bg-primary` | `#163300` (9.45:1) | `#9FE870` (9.45:1) | onPrimary on it |
| `onPrimary` | `text-on-primary` | `#9FE870` (9.45:1) | `#163300` (9.45:1) | on primary |
| `primaryHover` | `bg-primary-hover` | `#354F20` (6.22:1) | `#ABEB81` (9.90:1) | onPrimary on it, under a pointer |
| `success` | `text-success` | `#2A6410` (6.16:1) | `#AEEB85` (9.98:1) | worst surface |
| `warning` | `text-warning` | `#7F4E00` (6.03:1) | `#F2C266` (8.43:1) | worst surface |
| `danger` | `text-danger` | `#B3261E` (5.62:1) | `#FF9C8F` (6.91:1) | worst surface |
| `onDanger` | `text-on-danger` | `#FFFFFF` (6.54:1) | `#2A0905` (9.13:1) | on danger |
| `info` | `text-info` | `#1C5A92` (6.17:1) | `#93C6F2` (7.71:1) | worst surface |
| `sky` | `text-sky` | `#1C5E94` (5.55:1) | `#93C6F2` (6.91:1) | on its soft tint |
| `skySoft` | `bg-sky-soft` | `#D9EAF8` (12.52:1) | `#173650` (11.35:1) | text on it |
| `sun` | `text-sun` | `#7F4E00` (5.72:1) | `#F2C870` (8.29:1) | on its soft tint |
| `sunSoft` | `bg-sun-soft` | `#FFE6A6` (12.56:1) | `#3B2F10` (11.91:1) | text on it |
| `leaf` | `text-leaf` | `#2A6410` (6.04:1) | `#B8E38A` (8.00:1) | on its soft tint |
| `leafSoft` | `bg-leaf-soft` | `#DDF3C4` (12.97:1) | `#243F19` (10.59:1) | text on it |
| `fieldFrom` | `bg-field-from` | `#F1F9E2` (14.22:1) | `#15270D` (14.35:1) | text on it |
| `fieldTo` | `bg-field-to` | `#E6F6CF` (13.53:1) | `#1A3110` (12.79:1) | text on it |
| `band` | `bg-band` | `#163300` (13.12:1) | `#1E4510` (10.33:1) | onBand on it |
| `bandTo` | `bg-band-to` | `#1F4A0C` (9.68:1) | `#275A14` (7.73:1) | onBand on it |
| `onBand` | `text-on-band` | `#F3FBE8` (9.68:1) | `#F3FBE8` (7.73:1) | on the band (worst end) |
| `bandAccent` | `text-band-accent` | `#9FE870` (6.98:1) | `#9FE870` (5.57:1) | on the band (worst end) |
| `meadow` | `bg-meadow` | `#2B5A14` (5.53:1) | `#163300` (9.45:1) | bandAccent sprouts on it |
| `meadowFar` | `bg-meadow-far` | `#234F0F` (6.48:1) | `#386E21` (4.16:1) | bandAccent sprouts on it |
| `meadowMid` | `bg-meadow-mid` | `#255210` (6.21:1) | `#1E460A` (7.36:1) | bandAccent sprouts on it |
| `impactCo2` | `bg-impact-co2` | `#FFE6A6` (12.55:1) | `#F2C870` (8.80:1) | onImpact on it |
| `impactWater` | `bg-impact-water` | `#D9EAF8` (12.52:1) | `#93C6F2` (7.69:1) | onImpact on it |
| `impactWaste` | `bg-impact-waste` | `#DDF3C4` (12.97:1) | `#B8E38A` (9.54:1) | onImpact on it |
| `impactTrees` | `bg-impact-trees` | `#9FE870` (10.45:1) | `#AEEB85` (9.96:1) | onImpact on it |
| `onImpact` | `text-on-impact` | `#132A0B` (10.45:1) | `#163300` (7.69:1) | on the impact tiles (worst) |
| `flowerSky` / `flowerSun` | `MeadowScene` | `#D9EAF8` / `#FFE6A6` | `#93C6F2` / `#F2C870` | decorative |
| `shadow` | `bg-shadow` | `#132A0B` | `#000000` | decorative |

The ratio is the one that matters for the role: text on a surface or tint, a colour on the page,
or the label on a fill. Every text colour meets WCAG AA (4.5:1) on every surface it can sit on,
including both ends of the soft field and every tint; `onPrimary`/`onDanger` meet it on their
buttons; the tint colours, `borderStrong` and the focus ring (`accent`) meet 3:1, in both
themes. `test/tokens.test.ts` computes all of them from the tokens (`contrastPairs`), so a colour
change that breaks AA fails CI. `primary` is a fill only: text and links use `accent`. Light
cards are only 1.08:1 on the page, so `borderSubtle` and `shadows.light.card` set them apart; dark
cards stand out by their fill (`layerPairs`, 1.2:1).

- **Type:** Figtree for everything (`font-display` ExtraBold for the shared numbers and
  titles, `font-heading` Bold, `font-semibold` labels, `font-sans` body), scale
  12/13/15/17/22/28/44 (`text-caption` ... `text-display`), tight tracking on large sizes,
  `tabular-nums` (the `numeric` prop) for every number. Text scales with the system font size;
  the largest steps cap at 1.6-2x so they still fit a phone.
- **Spacing:** the 4 px grid only (`1`=4, `2`=8, `3`=12, `4`=16, `5`=20, `6`=24, `8`=32, `10`=40,
  `12`=48, `16`=64).
- **Radius:** `sm` 8, `md` 14 (controls, badges), `lg` 20 (cards), `xl` 28 (hero panels, sheets),
  `full` (buttons, segmented controls, chips).
- **Shadows:** `shadows[scheme].card` and `.raised` (CSS box-shadow, drawn by React Native and the
  web), from `useTheme().shadows`.
- **Sizes:** `touch` 44 (`min-h-touch`, every control), `content` 640 (reading column), `page`
  1080 (wide pages), `wide` 900 (from here: side navigation and two columns), `sideNav` 256,
  `tile` 150.
- **Motion:** 120 / 200 / 320 ms, the tally's count-up 900 ms, the sprout's settle 700 ms
  (ease-out, no overshoot), press scale 0.97 (rows
  0.985), hover 150 ms (`useFeedback`: press, hover, colours at once), a critically damped spring for sheets. All of it
  stops with the system's reduce-motion setting (`useReducedMotion`).

## Components

`Screen` (safe areas, keyboard avoiding, a reading column or a wide page, pull to refresh),
`Text` (variants and tones), `Button` (pills: primary / secondary / quiet / danger; `loading`
disables it and marks it busy), `TextField` (visible label, error announced, password
show/hide), `Card` (default, `soft` or on the `field`; `padded={false}` for a card with its own edges), `SoftField` (the soft colour field),
`Tally` (the big shared number: counts up, screen readers hear only the final value), `Avatar`
(privacy rules below), `Skeleton` + `LoadingRegion`, `Notice` (inline messages with a retry;
errors are alerts), `SegmentedControl`, `ChoiceCard` and `Checkbox` (real radios and checkboxes),
`Sheet` (a modal sheet for a short explanation). Every control is at least 44 pt and shows a
focus ring for keyboard users.

**Icons and illustrations** (drawn here with react-native-svg, bundled, no runtime fetch):
`Icon` (transport, water, energy, nature, waste, food, sprout, air, people), `IconBadge` and
`CategoryBadge` (an icon on its soft tint; `categoryKind` maps a catalogue category to its
family, with a sprout as the fallback), `SproutMark` and `SeedMark`, `SproutScene` (the morning
scene; `settle` grows the sprout once), `Band` (the hero band: full-bleed on phones, a card when
wide; `variant="strip"` across the top of a card) and `Meadow` (one sprout per `fieldUnit(n, 40)`
people at fixed, seeded spots, a seed for the rest, the newest sprout growing in 400 ms;
`noun` and `unit` for a circle's challenge, `tufts` for grass while there are few), and
`MeadowGround` (a low strip that counts nothing: under the log form, the moment after and the profile on Me). All
decorative except `Meadow`, which says the number in one label.

**Avatar and privacy (ADR 0006):** a public person shows their picture when the API gives one.
Everyone else (anonymous people, public people without a picture, a picture that fails) gets the
same neutral sprout on a soft green: never initials, never a colour of their own.

## Scripts

`pnpm --filter @ecorise/ui typecheck | lint | test` (or `make app-check`).
