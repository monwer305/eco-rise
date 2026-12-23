# @ecorise/ui

Design tokens and shared React Native components of the EcoRise app (iOS, Android and web).
The direction is decided (2026-12-22, `docs/frontend-guidelines.md` section 4): **warm, tactile,
grounded**, a well-made field notebook. Paper-warm surfaces, ink text, one living green accent,
numbers that feel like a shared tally.

Source only (no build step): Metro and Jest compile it from `src/`.

## Tokens (`src/tokens.ts`)

The only source of colours, type, spacing, radius and motion. `src/tailwind.ts` turns them into
the Tailwind preset NativeWind compiles (Tailwind's own scales are **replaced**, so a class
outside the tokens doesn't exist), and `<ThemeProvider>` publishes the colours as CSS variables
for the system's light or dark scheme. Components that need a raw value use `useTheme()`.

| Token | Class | Light | Dark |
| --- | --- | --- | --- |
| `surface` | `bg-surface` | `#F6F1E7` | `#161B17` |
| `surfaceElevated` | `bg-surface-elevated` | `#FFFBF3` | `#1F261F` |
| `surfaceSunken` | `bg-surface-sunken` | `#ECE4D4` | `#0F130F` |
| `borderSubtle` | `border-border-subtle` | `#DDD3C1` | `#313B31` |
| `borderStrong` | `border-border-strong` | `#857A68` | `#7A877A` |
| `text` | `text-ink` | `#1F2A24` | `#EFE9DC` |
| `textMuted` | `text-ink-muted` | `#5B584E` | `#B2AD9E` |
| `accent` | `bg-accent`, `text-accent` | `#2F6B3F` | `#8FCB8F` |
| `accentSoft` | `bg-accent-soft` | `#E1EADB` | `#243526` |
| `onAccent` | `text-on-accent` | `#FFFBF3` | `#0F2414` |
| `success` / `warning` / `danger` / `info` | `text-success` ... | `#2E6A3A` / `#875500` / `#A3362A` / `#2C5C85` | `#8FCB8F` / `#E3B366` / `#F29A88` / `#9CC4E9` |
| `onDanger` | `text-on-danger` | `#FFFBF3` | `#2A0E09` |

Every text colour meets WCAG AA (4.5:1) on every surface, `onAccent`/`onDanger` on their
buttons, and `borderStrong` 3:1 for control outlines, in both themes: `test/tokens.test.ts`
computes them from the tokens (`contrastPairs`), so a colour change that breaks AA fails CI.

- **Type:** Fraunces (display: headings, the shared tally) and Inter (everything else), scale
  12/14/16/20/24/32/48 (`text-caption` ... `text-display`), tight tracking on large sizes,
  `tabular-nums` (the `numeric` prop) for every number. Text scales with the system font size;
  the largest steps cap at 1.6-2x so they still fit a phone.
- **Spacing:** the 4 px grid only (`1`=4, `2`=8, `3`=12, `4`=16, `6`=24, `8`=32, `12`=48, `16`=64).
- **Radius:** `sm` 6 (controls), `md` 12 (cards), `lg` 20, `full`.
- **Sizes:** `touch` 44 (`min-h-touch`, every control), `content` 640 (reading column).
- **Motion:** 120 / 200 / 320 ms, the tally's count-up 900 ms, press scale 0.97, a spring for
  sheets. All of it stops with the system's reduce-motion setting (`useReducedMotion`).

## Components

`Screen` (safe areas, keyboard avoiding, readable column, pull to refresh), `Text` (variants and
tones), `Button` (primary / secondary / quiet / danger; `loading` disables it and marks it
busy), `TextField` (visible label, error announced, password show/hide), `Card`, `Tally` (the
big shared number: counts up, screen readers hear only the final value), `Avatar` (privacy
rules below), `Skeleton` + `LoadingRegion`, `Notice` (inline messages with a retry; errors are
alerts), `SegmentedControl`, `ChoiceCard` and `Checkbox` (real radios and checkboxes).
Every control is at least 44 pt and shows a focus ring for keyboard users.

**Avatar and privacy (ADR 0006):** an anonymous person is always the neutral placeholder: never
initials, never a colour from their name. A public person shows their picture when the API gives
one, else initials on a palette colour derived from the name (`avatarPalette`, AA-checked).

## Scripts

`pnpm --filter @ecorise/ui typecheck | lint | test` (or `make app-check`).
