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
| `surface` | `bg-surface` | `#CFF0DC` (13.30:1) | `#0B2116` (15.07:1) | text on it |
| `canvasFrom` / `canvasTo` | `Canvas` | `#CFF0DC` / `#D3E9F8` (13.02:1) | `#0B2116` / `#0A1C26` (15.07:1) | text on it (worst end) |
| `surfaceElevated` | `bg-surface-elevated` | `#FFFFFF` (16.29:1) | `#1D3428` (11.90:1) | text on it |
| `surfaceSunken` | `bg-surface-sunken` | `#C6EBD3` (12.58:1) | `#07170F` (16.46:1) | text on it |
| `borderSubtle` | `border-border-subtle` | `#C9E3D2` | `#243629` | decorative |
| `borderStrong` | `border-border-strong` | `#6F8276` (3.16:1) | `#71907C` (3.80:1) | worst surface |
| `text` | `text-ink` | `#10241A` (12.58:1) | `#E9F5EC` (11.90:1) | worst surface |
| `textMuted` | `text-ink-muted` | `#4A5D51` (5.45:1) | `#A5BAAC` (6.49:1) | worst surface |
| `accent` | `text-accent` | `#1A7340` (4.54:1) | `#7EDB9F` (7.95:1) | worst surface |
| `accentSoft` | `bg-accent-soft` | `#DCF2E1` (13.83:1) | `#173A25` (11.23:1) | text on it |
| `primary` | `bg-primary` | `#2FB463` (6.13:1) | `#5CD68A` (8.96:1) | onPrimary on it |
| `onPrimary` | `text-on-primary` | `#04250F` (6.13:1) | `#04250F` (8.96:1) | on primary |
| `success` | `text-success` | `#1A7340` (4.54:1) | `#7EDB9F` (7.95:1) | worst surface |
| `warning` | `text-warning` | `#8A5A00` (4.58:1) | `#F0C068` (7.91:1) | worst surface |
| `danger` | `text-danger` | `#B3261E` (5.05:1) | `#FF9C8F` (6.61:1) | worst surface |
| `onDanger` | `text-on-danger` | `#FFFFFF` (6.54:1) | `#2A0905` (9.13:1) | on danger |
| `info` | `text-info` | `#1F5F99` (5.14:1) | `#8EC5F5` (7.28:1) | worst surface |
| `sky` | `text-sky` | `#24679C` (4.77:1) | `#8EC5F5` (6.85:1) | on its soft tint |
| `skySoft` | `bg-sky-soft` | `#D3E8F8` (12.93:1) | `#17364D` (11.21:1) | text on it |
| `sun` | `text-sun` | `#8A5A00` (5.03:1) | `#F0C870` (8.28:1) | on its soft tint |
| `sunSoft` | `bg-sun-soft` | `#FFEBB8` (13.83:1) | `#3A2F12` (11.75:1) | text on it |
| `leaf` | `text-leaf` | `#2E6618` (5.68:1) | `#B3DD82` (7.76:1) | on its soft tint |
| `leafSoft` | `bg-leaf-soft` | `#DDEFC4` (13.35:1) | `#223D1B` (10.70:1) | text on it |
| `fieldFrom` | `bg-field-from` | `#E2F1FC` (14.13:1) | `#0F2738` (13.70:1) | text on it |
| `fieldTo` | `bg-field-to` | `#E3F6E3` (14.39:1) | `#11301E` (12.79:1) | text on it |
| `band` | `bg-band` | `#2FB463` (6.13:1) | `#174D2E` (8.77:1) | onBand on it |
| `bandTo` | `bg-band-to` | `#45C777` (7.59:1) | `#1C5E37` (6.93:1) | onBand on it |
| `onBand` | `text-on-band` | `#04250F` (6.13:1) | `#E9F5EC` (6.93:1) | on the band (worst end) |
| `bandAccent` | `text-band-accent` | `#04250F` (6.13:1) | `#9BE8B6` (5.40:1) | on the band (worst end) |
| `meadow` | `bg-meadow` | `#A8E6BE` (11.54:1) | `#24704A` (4.18:1) | bandAccent sprouts on it |
| `shadow` | `bg-shadow` | `#10241A` | `#000000` | decorative |

The ratio is the one that matters for the role: text on a surface or tint, a colour on the page,
or the label on a fill. Every text colour meets WCAG AA (4.5:1) on every surface it can sit on,
including both ends of the soft field and every tint; `onPrimary`/`onDanger` meet it on their
buttons; the tint colours, `borderStrong` and the focus ring (`accent`) meet 3:1, in both
themes. `test/tokens.test.ts` computes all of them from the tokens (`contrastPairs`), so a colour
change that breaks AA fails CI. The bright `primary` is a fill only (2.5:1 against the light
page): text and links use `accent`.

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
  (ease-out, no overshoot), press scale 0.97, a critically damped spring for sheets. All of it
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
people at fixed, seeded spots, a seed for the rest, the newest sprout growing in 400 ms). All
decorative except `Meadow`, which says the number in one label.

**Avatar and privacy (ADR 0006):** a public person shows their picture when the API gives one.
Everyone else (anonymous people, public people without a picture, a picture that fails) gets the
same neutral sprout on a soft green: never initials, never a colour of their own.

## Scripts

`pnpm --filter @ecorise/ui typecheck | lint | test` (or `make app-check`).
