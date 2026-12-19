# lockedin Design System

The exact design and style reference for lockedin, taken from the shipped frontend code. Every value in this document exists in `frontend/css/` or `frontend/*.html`; where a value is repeated ad hoc instead of tokenized, that is stated plainly.

## Document control

| Field | Detail |
| :--- | :--- |
| Document | `docs/DESIGN.md`, lockedin design system reference |
| Version | 1.1 |
| Status | Living document |
| Owner | [Abdul Hayy Khan](https://abdulhayykhan.dev) |
| Applies to | lockedin webapp frontend (`frontend/`) |
| Last updated | 2026-12-19 |

### Canonical sources

| Layer | File |
| :--- | :--- |
| Tokens, base type, container | `frontend/css/base.css` |
| Shared components and app shell | `frontend/css/components.css` |
| Homepage and hero | `frontend/css/pages/home.css` |
| Sign in and onboarding | `frontend/css/pages/auth.css` |
| Dashboard | `frontend/css/pages/dashboard.css` |
| Vault | `frontend/css/pages/vault.css` |
| Calendar | `frontend/css/pages/calendar.css` |
| Study | `frontend/css/pages/study.css` |

Every page loads `base.css` then `components.css`, then at most one page stylesheet. There is no CSS framework and no build step.

### Document conventions

| Convention | Meaning |
| :--- | :--- |
| Exact value | Copied from shipped code, with the source file cited per token group |
| Token | A CSS custom property defined in `frontend/css/base.css` |
| Ad hoc value | A literal repeated in page CSS instead of a token; flagged wherever it occurs |
| Not defined in code | The state, token, or treatment does not exist in the shipped code; nothing is invented to fill the gap |
| Canonical | Where surfaces could differ, the webapp values in this document win |

## Table of contents

1. [Overview](#1-overview)
2. [Brand](#2-brand)
3. [Color](#3-color)
4. [Typography](#4-typography)
5. [Spacing and layout](#5-spacing-and-layout)
6. [Shape, borders and elevation](#6-shape-borders-and-elevation)
7. [Gradients and texture](#7-gradients-and-texture)
8. [Motion](#8-motion)
9. [Theming](#9-theming)
10. [Components](#10-components)
11. [Patterns](#11-patterns)
12. [Accessibility](#12-accessibility)
13. [Voice and content](#13-voice-and-content)
14. [Usage guidelines](#14-usage-guidelines)
15. [Known inconsistencies and technical debt](#15-known-inconsistencies-and-technical-debt)
16. [Related documents](#16-related-documents)
17. [Change log](#17-change-log)

## 1. Overview

The system is built on three named colors, stated in the header comment of `base.css`:

- **Ink** `#17153b` and **paper** `#f4f5fa` are the base.
- **Highlighter yellow** `#ffd43b` marks where you are: active navigation, the brand mark, text selection, and focus in dark mode.
- **Indigo** `#4f46e5` is for actions: primary buttons, links, checked and selected states.

The visual metaphor is a student's notebook. Ink panels carry ruled-paper lines, the hero has a pink margin line, day names sit on a highlighter swipe, and reminders carry a yellow left rule. Everything after the hero stays quiet: paper background, white cards, hairline borders.

Mobile first. Layout grows from a single column, and every control is at least `44px` tall.

### 1.1 Design principles

| Principle | Implementation in code |
| :--- | :--- |
| Two jobs, two colors | Highlighter marks where you are; indigo performs actions. The jobs never swap. |
| Notebook, then quiet | Ruled paper, margin line, and highlighter swipe on ink surfaces; paper, white cards, and hairlines everywhere else. |
| Mobile first | Single column by default; controls at least `44px` tall; layout grows at the breakpoints in section 5. |
| Tokens before literals | Semantic tokens carry both themes; ad hoc literals are recorded as debt in section 15. |
| Honest states | Loading is status text in place; empty states invite the next action; automated work is named and reversible. |

## 2. Brand

Source: `frontend/css/components.css` (`.brand`, `.brand-mark`), `frontend/icons/favicon.svg`, page heads in `frontend/*.html`.

| Element | Exact treatment |
| :--- | :--- |
| Wordmark | Lowercase `lockedin`, Bricolage Grotesque `800`, `1.2rem`, letter-spacing `-0.03em`, gap `0.55rem` from the mark (`.brand`) |
| Brand mark | `30px` square, radius `9px`, background `#ffd43b`, ink lock glyph at `18px` (`.brand-mark`) |
| Lock glyph | Inline SVG, `viewBox="0 0 24 24"`, `fill="none"`, `stroke="currentColor"`, `stroke-width="2"`, round caps and joins; body rect `x=5 y=11 w=14 h=10 rx=2.5`, shackle path `M8 11V7.5a4 4 0 0 1 8 0V11` |
| Favicon | `frontend/icons/favicon.svg`: `64x64` viewBox, yellow rounded square `rx=19.2` in `#FFD43B`, ink `#17153B` lock at stroke-width `2.4` scaled `1.6` |
| Browser theme color | `#17153b` on all 20 pages |
| Tagline | "Your whole semester, locked in." |
| Hero headline | "Start this semester locked in." in the current homepage copy; the page title pairs the wordmark with the tagline |

The pitch deck uses the same palette (navy `#17153B`, lavender `#F4F5FA`, indigo `#4F46E5`, yellow `#FFD43B`) and the same two type families, so deck and webapp are one system. Where they could differ, the webapp values in this document are canonical.

## 3. Color

Defined in `frontend/css/base.css` under `:root`, with dark overrides under `:root[data-theme="dark"]` and inside `@media (prefers-color-scheme: dark)`.

### 3.1 Brand constants

Same in both themes.

| Token | Value | Usage |
| :--- | :--- | :--- |
| `--ink` | `#17153b` | Base ink, nav background in light mode, text on yellow |
| `--paper` | `#f4f5fa` | Light background base |
| `--highlighter` | `#ffd43b` | Where you are: active nav, brand mark, selection, dark focus |

### 3.2 Semantic tokens

| Token | Light value | Dark value | Usage |
| :--- | :--- | :--- | :--- |
| `--bg` | `#f4f5fa` (via `--paper`) | `#0f0e24` | Page background |
| `--surface` | `#ffffff` | `#17163a` | Cards, inputs, tab bar |
| `--surface-2` | `#eceef6` | `#201f4a` | Quiet fills, hovers, code, pills |
| `--text` | `#17153b` (via `--ink`) | `#eeeef8` | Primary text |
| `--muted` | `#53557a` | `#a7a8cc` | Secondary text, labels, placeholders |
| `--border` | `#dcdfeb` | `#2b2a5a` | Hairline borders |
| `--border-strong` | `#c3c6d8` | `#3c3b74` | Input borders, dashed empty states |
| `--accent` | `#4f46e5` | `#5b52ee` | Primary actions, selected states |
| `--accent-hover` | `#4338ca` | `#6d65f3` | Primary button hover |
| `--accent-contrast` | `#ffffff` | `#ffffff` (not overridden) | Text on accent |
| `--accent-text` | `#4338ca` | `#b8b2ff` | Links and accent-colored text |
| `--accent-soft` | `#ebeafd` | `#25235a` | Accent tint fills, focus ring halo, date blocks |
| `--success` | `#0f7a52` | `#4fd39d` | Confirmed, done, positive status |
| `--success-soft` | `#e2f5ec` | `#133a33` | Success tint fill |
| `--warning` | `#9a5400` | `#ffc06b` | Unconfirmed, caution |
| `--warning-soft` | `#fdf0dc` | `#3a2c16` | Warning tint fill |
| `--danger` | `#c0343a` | `#ff8a8f` | Errors, conflict, destructive |
| `--danger-soft` | `#fde8e8` | `#3d1b2a` | Danger tint fill |
| `--focus` | `#4f46e5` | `#ffd43b` (via `--highlighter`) | Focus-visible outline |
| `--nav-bg` | `#17153b` (via `--ink`) | `#0b0a1c` | Sidebar background |
| `--nav-text` | `#c9caea` | `#c9caea` (not overridden) | Sidebar link text |
| `--nav-text-strong` | `#ffffff` | `#ffffff` (not overridden) | Sidebar headings and hover text |
| `--nav-hover` | `rgba(255, 255, 255, 0.07)` | Same (not overridden) | Sidebar link hover fill |

### 3.3 Ad hoc colors

These appear as literals in page CSS. They are part of the shipped look, but they are not tokens and some do not adapt to dark mode. See DS-01 and DS-02 in section 15.

| Value | Location | Notes |
| :--- | :--- | :--- |
| `#ffca0a` | `.btn-highlight:hover` in `home.css` | Darker highlighter on hover |
| `#c9caea`, `#d9daf2`, `#cfd0ec`, `#e3e4f7`, `#a7a8cc` | Ink-panel text in `home.css` and `auth.css` | Lavender text steps on ink; `#a7a8cc` equals dark `--muted` |
| `#8e90bd` | `.nav-group-label` in `components.css` | Sidebar group labels |
| `#6a6c8e`, `#8a8cab` | Hero mini window text in `home.css` | Muted steps inside the illustrated app window |
| `#e5484d`, `#f08c2b`, `#3b7be8` | `.ft-pdf`, `.ft-ppt`, `.ft-doc` in `home.css` | File-type chips in the hero illustration only |
| `#12a06a`, `#0b6b47`, `#ddf4ea` | Hero done tick and confirmed chip in `home.css` | Brighter than the success token; illustration only |
| `#2a2770`, `#8d84ff` | Hero agent card and its conic icon in `home.css` | Illustration only |
| `#f0f1f7`, `#e3e5f0`, `#e6e7f2` | Hero chip, progress bar, ring track in `home.css` | Illustration only |
| `#16a34a`, `#d97706`, `#dc2626` | `.badge-confirmed`, `.badge-unconfirmed`, `.badge-conflict` in `calendar.css` | Hardcoded; these do not adapt to dark mode, unlike the tokenized `.status-*` pills in `components.css` |
| `#b45309`, `#92400e`, dark `#fbbf24` | `.pill-warn` in `vault.css` | Border stays `#b45309` in dark mode; only text color changes |
| `rgba(255, 120, 150, 0.28)` | `.hero::before` in `home.css` | Notebook margin line |
| `rgba(91, 82, 238, 0.45)` and `rgba(91, 82, 238, 0.55)` | Hero and auth panel glows | Indigo radial glow; `91, 82, 238` is dark `--accent` `#5b52ee` in rgb form |
| `rgba(15, 14, 36, 0.55)` | `.sheet::backdrop` in `components.css` | More-sheet scrim, with `blur(2px)` |
| `rgba(15, 23, 42, 0.55)` | `.vault-dialog::backdrop` in `vault.css` | Dialog scrim; a different navy than the sheet scrim |

## 4. Typography

Loaded on 18 pages from Google Fonts with `display=swap`:

```text
Atkinson Hyperlegible Next: wght 400;700
Bricolage Grotesque: opsz 12..96, wght 600..800
```

### 4.1 Font stacks

Source: `frontend/css/base.css`.

| Token | Value | Usage |
| :--- | :--- | :--- |
| `--font-ui` | `"Atkinson Hyperlegible Next", "Atkinson Hyperlegible", system-ui, -apple-system, "Segoe UI", Roboto, sans-serif` | Body, controls, labels |
| `--font-display` | `"Bricolage Grotesque", var(--font-ui)` | Headings, wordmark, display numbers |

### 4.2 Type scale

Source: `frontend/css/base.css` and component rules in `components.css` and page CSS. There is no modular type scale token; sizes are chosen per component.

| Element | Family | Size | Weight | Line height | Tracking |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Body | UI | `1rem` | `400` | `1.55` | Normal |
| `h1` | Display | `clamp(1.6rem, 1.2rem + 1.8vw, 2.25rem)` | `700` | `1.15` | `-0.015em` |
| `h2` | Display | `1.2rem` | `700` | `1.15` | `-0.015em` |
| `h3` | Display | `1.05rem` | `700` | `1.15` | `-0.015em` |
| `h4` | Display | Inherits body size | `700` | `1.15` | `-0.015em` |
| Hero title `.hero-title` | Display | `clamp(2.6rem, 1.6rem + 5vw, 4.6rem)` | `800` | `0.98` | `-0.04em`, plus `font-variation-settings: "opsz" 96` |
| Section head `h2` | Display | `clamp(1.8rem, 1.3rem + 2vw, 2.7rem)` | `800` | `1.15` | `-0.03em` |
| CTA `h2` | Display | `clamp(2rem, 1.4rem + 3vw, 3.4rem)` | `800` | `1.15` | `-0.035em` |
| Dashboard greeting | Display | `clamp(1.9rem, 1.3rem + 2.4vw, 2.8rem)` | `800` | `1.15` | `-0.03em` |
| Auth panel title | Display | `2.2rem` | `800` | `1.05` | `-0.03em` |
| Brand wordmark | Display | `1.2rem` | `800` | Normal | `-0.03em` |
| Lead `.lead` | UI | `1.08rem`, max `62ch`, muted | `400` | `1.55` | Normal |
| Page intro `.page-intro` | UI | Inherits, max `60ch`, muted | `400` | `1.55` | Normal |
| Button | UI | `0.95rem` (`1.02rem` large, `0.88rem` small) | `700` | `1.2` | Normal |
| Form label | UI | `0.9rem` | `700` | `1.55` | Normal |
| Input text | UI | `1rem` (stops iOS field zoom) | `400` | Normal | Normal |
| Badge | UI | `0.82rem` | `700` | `1.4` | Normal |
| Pill | UI | `0.85rem` | `400` (`700` for pill links) | `1.55` | Normal |
| Status pill | UI | `0.78rem` | `700` | `1.55` | Normal |
| Sidebar link | UI | `0.93rem` | `700` | `1.55` | Normal |
| Sidebar group label | UI | `0.78rem`, color `#8e90bd` | `700` | `1.55` | Normal |
| Tab bar label | UI | `0.72rem` | `700` | `1.55` | Normal |
| Toast | UI | `0.93rem` | `400` | `1.55` | Normal |
| Inline `code` | Inherits UI | `0.92em`, padding `0.1em 0.35em`, radius `6px`, background `--surface-2` | Inherits | Inherits | Normal |

### 4.3 Typography rules and observed usage

| Rule | Value |
| :--- | :--- |
| Heading wrap and margin | `text-wrap: balance`; `margin: 0 0 0.5rem` |
| Paragraph margin | `margin: 0 0 0.75rem` |
| Links | `--accent-text` with `text-underline-offset: 0.18em` |
| Text selection | Highlighter yellow with ink text |
| Body rendering | Antialiased (`-webkit-font-smoothing: antialiased`), transparent tap highlight |
| Recurring size steps | `0.78rem`, `0.82rem`, `0.85rem`, `0.88rem`, `0.9rem`, `0.92rem`, `0.93rem`, `0.95rem`, `1rem`, `1.05rem`, `1.08rem`, `1.2rem`, plus the fluid display clamps above |

Observed weights in CSS: `700` is the workhorse (34 declarations), `800` is display emphasis (8), `600` appears 3 times (segmented control, vault item title button, flashcard summary), `400` appears twice as an explicit reset. Note that Atkinson is only loaded at `400` and `700`, so the three `600` declarations render with the nearest loaded weight or synthetic bolding depending on browser (DS-04). Bricolage is loaded as a variable range `600..800`.

## 5. Spacing and layout

There is no spacing scale token (DS-10). Spacing is written per component in `rem`, and the recurring rhythm is:

| Pattern | Values in code |
| :--- | :--- |
| Grid and stack gap | `1rem` (`.stack`, `.grid-2`, `.grid-3`, `.dash-grid`, `.vault-layout`, `.bento`) |
| Tight gaps | `0.35rem`, `0.4rem`, `0.5rem` (13 uses), `0.6rem`, `0.65rem`, `0.75rem` (7 uses) |
| Section padding, homepage | `3.5rem 0`, growing to `5.5rem 0` at `960px` |
| App page padding | `.page-main` `1.25rem 0 3rem`, growing to `2.25rem 0 4rem` at `1024px` |
| Card padding | `1.1rem`, growing to `1.35rem` at `640px` |
| Container | `width: min(1120px, 100% - 2rem)`, growing to `min(1120px, 100% - 3rem)` at `720px` |
| Auth column | `min(1040px, 100% - 2rem)`; onboarding wide card `min(760px, 100% - 2rem)` |
| Sidebar width | `--sidebar-w: 248px` |
| Tab bar height | `--tabbar-h: 64px` (56px at or below 720px), plus `env(safe-area-inset-bottom)` |

### 5.1 Breakpoints

All `min-width` except one.

| Breakpoint | Uses | Changes |
| :--- | :--- | :--- |
| `560px` | 1 | Hero buttons stop stretching |
| `640px` | 2 | Card padding grows; `.grid-2` and `.grid-3` become auto-fit; custom course row becomes 3 columns |
| `720px` | 1 | Container gutters widen |
| `760px` | 4 | Quick actions 4 across; dashboard grid 2 columns; bento grid; trust list 2 columns; footer 3 columns |
| `860px` | 2 | Auth two columns with ink panel; vault tree sidebar appears |
| `900px` | 2 | Public header links appear; week timeline becomes 4 columns |
| `960px` | 3 | Hero two columns; section padding grows; FAQ two columns |
| `1024px` | 3 | App shell switches to sidebar; toasts move bottom right; vault tree offset adjusts |
| `1100px` | 1 | Trust list 4 columns |
| `1180px` | 1 | Dashboard grid 3 columns (`1.2fr 1fr 1fr`) |
| `max-width: 859px` | 1 | Vault tree folds into a Folder button |

### 5.2 Grid patterns

| Pattern | Value |
| :--- | :--- |
| `.grid-2` | `repeat(auto-fit, minmax(260px, 1fr))` from `640px` |
| `.grid-3` | `repeat(auto-fit, minmax(220px, 1fr))` from `640px` |
| Homepage bento | 6 columns from `760px`: vault tile spans 4 by 2, tracker and study span 2, section and people span 3 |
| Vault layout | `270px` tree plus fluid content from `860px`, tree sticky at `top: 5rem` (`2.25rem` from `1024px`) |

## 6. Shape, borders and elevation

### 6.1 Radius tokens

Source: `frontend/css/base.css`.

| Token | Value | Usage |
| :--- | :--- | :--- |
| `--r-sm` | `10px` | Buttons, inputs, icon buttons, date blocks, reminders, tasks |
| `--r-md` | `14px` | Cards, large buttons, toasts, sheet links, mini cards, review box |
| `--r-lg` | `22px` | Auth card and panel, bento tiles, top corners of the More sheet |
| `--radius` | `var(--r-sm)` | Alias used by calendar, study, and vault page CSS (11 uses) |
| Pill radius | `999px` | Badges, pills, status pills, segmented options, tab icon, sheet grip, hero kicker |
| Circle | `50%` | Toast dot, FAQ toggle, pill remove, timeline dots, progress ring |

Ad hoc radii outside the tokens (DS-08): `8px` (toast action, site links, tree buttons, tree highlight), `9px` (brand mark), `12px` (quick action icon), `6px` (inline code, mini deadline tag), `5px` (tick box), `3px` (auth point marker, sidebar active bar end). The hero illustration uses `em` radii so it scales as one object.

### 6.2 Borders

| Treatment | Value | Usage |
| :--- | :--- | :--- |
| Standard | `1px solid` in `--border` | Quiet edges |
| Strong | `1px solid` in `--border-strong` | Inputs, dashed empty states |
| Heavy | `2px` | Drop zone dashed border, timeline rules, trust list top rules |
| Accent rule | `3px` | Reminder left rule in highlighter yellow, sidebar active bar |

### 6.3 Elevation

| Token | Light value | Dark value | Usage |
| :--- | :--- | :--- | :--- |
| `--shadow-1` | `0 1px 2px rgba(23, 21, 59, 0.06), 0 1px 1px rgba(23, 21, 59, 0.03)` | `0 1px 2px rgba(0, 0, 0, 0.4)` | Cards, quick actions, mini cards |
| `--shadow-2` | `0 18px 40px -18px rgba(23, 21, 59, 0.28), 0 2px 6px rgba(23, 21, 59, 0.06)` | `0 18px 40px -18px rgba(0, 0, 0, 0.7)` | Auth card, toasts, vault bento tile |
| `--shadow-3` | `0 40px 80px -30px rgba(23, 21, 59, 0.45)` | `0 40px 80px -30px rgba(0, 0, 0, 0.8)` | More sheet |

Component shadows outside the tokens:

| Component | Value |
| :--- | :--- |
| Primary button | `0 1px 0 rgba(255, 255, 255, 0.18) inset, 0 6px 16px -8px rgba(79, 70, 229, 0.8)` |
| Highlight button | `0 10px 24px -12px rgba(255, 212, 59, 0.9)` |
| Tab bar | `0 -8px 24px -18px rgba(23, 21, 59, 0.35)` |
| Input focus halo | `0 0 0 4px var(--accent-soft)` |

### 6.4 Z-index scale

| Value | Usage |
| :--- | :--- |
| `40` | App topbar, tab bar, sidebar |
| `50` | Public site header |
| `1000` | Toasts |
| `300` | Skip link |

Native modal dialogs render in the browser top layer above all of these, so the toast container is hosted inside the open modal dialog while one is open and returns to the body when it closes.

## 7. Gradients and texture

| Treatment | Exact value | Location |
| :--- | :--- | :--- |
| Ink hero | `radial-gradient(60rem 30rem at 85% 30%, rgba(91, 82, 238, 0.45), transparent 60%)` over ruled lines over `--ink` | `.hero` |
| Ruled paper | `repeating-linear-gradient(to bottom, transparent 0 31px, rgba(255, 255, 255, 0.045) 31px 32px)` | `.hero`, `.cta`; auth panel uses `0.05` alpha |
| Margin line | `1px` at `left: clamp(0.6rem, 3vw, 3rem)`, `rgba(255, 120, 150, 0.28)` | `.hero::before` |
| Auth panel glow | `radial-gradient(30rem 20rem at 100% 0%, rgba(91, 82, 238, 0.55), transparent 60%)` | `.auth-panel` |
| Vault tile glow | `radial-gradient(40rem 20rem at 100% 0%, rgba(91, 82, 238, 0.55), transparent 60%)` | `.tile-vault` |
| Highlighter swipe | `linear-gradient(transparent 55%, color-mix(in srgb, var(--highlighter) 70%, transparent) 55%)` | `.day-name` |
| Agent icon | `conic-gradient(from 200deg, var(--highlighter), #8d84ff, var(--highlighter))` | Hero illustration |
| Progress ring | `radial-gradient(closest-side, #fff 72%, transparent 73%)` over `conic-gradient(var(--accent) calc(var(--p) * 1%), #e6e7f2 0)` | Hero illustration |
| Review tint | `color-mix(in srgb, var(--highlighter) 8%, var(--surface))` with a `1px` highlighter border | `.review` |
| Glass header | `color-mix(in srgb, var(--bg) 82%, transparent)` with `backdrop-filter: saturate(1.6) blur(14px)` | `.site-header`; app topbar uses `85%` |

Ink surfaces (hero, CTA, auth panel, vault tile, sidebar, toast) stay ink in both themes. The homepage header over the hero is ink at `90%` via `color-mix(in srgb, var(--ink) 90%, transparent)`.

## 8. Motion

| Token or rule | Value |
| :--- | :--- |
| `--ease-out` | `cubic-bezier(0.16, 1, 0.3, 1)` |
| Button transition | `background-color 0.15s, border-color 0.15s, color 0.15s, transform 0.1s`; active press `translateY(1px)` |
| Input transition | `border-color 0.15s, box-shadow 0.15s` |
| Tab icon, FAQ toggle, tree chevron | `0.2s` |
| Quick action | `border-color 0.15s, transform 0.15s`; active `scale(0.98)` |
| Toast entrance | `toast-in 0.3s var(--ease-out)`, from `opacity: 0` and `translateY(8px)` |
| Sheet entrance | `sheet-up 0.28s var(--ease-out)`, from `translateY(40px)` and `opacity: 0` |
| Hero rig | `rig-in 1.6s var(--ease-out)`; planes `plane-in 1.1s var(--ease-out) both` with per-plane delays `0.05s` to `0.95s`; pointer tilt transitions `transform 0.6s var(--ease-out)` |
| Lock shackle | `shackle-close 0.45s cubic-bezier(0.3, 1.6, 0.6, 1) 1.75s both`, from `translateY(-7px)`; the one orchestrated moment, everything lands then the lock clicks shut |
| Reduced motion | `@media (prefers-reduced-motion: reduce)` kills all transitions and animations with `!important`; hero tilt also checks it in JS |

Toast timing in `frontend/js/lib/ui.js`: `4500ms` default, `10000ms` when the toast carries an action such as Undo, so keyboard and screen reader users can reach it.

## 9. Theming

| Behavior | Implementation |
| :--- | :--- |
| Explicit choice wins | The toggle writes `light` or `dark` to `localStorage` under the key `lockedin_theme` and sets `data-theme` on the root element (`frontend/js/lib/ui.js`, duplicated in `frontend/js/pages/home.js` so the homepage stays free of Firebase) |
| No saved choice | `@media (prefers-color-scheme: dark)` applies the dark tokens to `:root:not([data-theme="light"])`, and the toggle reads the device setting to decide the next theme |
| No flash of wrong theme | Every page runs an inline head script before CSS paints: it reads `lockedin_theme` and sets `data-theme` |
| Native controls match | `color-scheme: light` or `dark` is set with the tokens so scrollbars and form controls match |
| Focus color flips | Indigo `#4f46e5` in light, highlighter `#ffd43b` in dark; on ink surfaces (hero, ink header, CTA, sidebar) focus is always highlighter yellow |
| Toggle placement | Moon icon button labelled "Switch light or dark theme" in the topbar and public header, a "Switch theme" sidebar row, and a "Theme" button in the More sheet |


## 10. Components

Each component follows the same specification template: purpose, anatomy and variants, states, and usage notes. A state marked "Not defined in code" does not exist in the shipped CSS.

### 10.1 Buttons

**Purpose.** All actions. Base `.btn` in `frontend/css/components.css`: inline-flex, centered, gap `0.5rem`, min-height `44px`, padding `0.6rem 1.15rem`, radius `--r-sm`, `1px` transparent border, weight `700`, size `0.95rem`, line-height `1.2`. Icons inside are `18px`. `touch-action: manipulation` removes tap delay.

| Variant | Background | Text | Border | Hover |
| :--- | :--- | :--- | :--- | :--- |
| `.btn-primary` | `--accent` | `#ffffff` | Transparent | `--accent-hover` |
| `.btn-secondary` | `--surface` | `--text` | `--border-strong` | `--surface-2` |
| `.btn-ghost` | Transparent | `--muted` | `--border` | `--surface-2` fill, `--text` |
| `.btn-danger` | Transparent | `--danger` | `currentColor` | `--danger-soft` fill |
| `.btn-highlight` (home) | `#ffd43b` | `--ink` | Transparent | `#ffca0a` |
| `.btn-on-ink` (home) | Transparent | `#ffffff` | `rgba(255, 255, 255, 0.28)` | `rgba(255, 255, 255, 0.08)` fill |

| Size | Min-height | Padding | Font size | Radius |
| :--- | :--- | :--- | :--- | :--- |
| Default `.btn` | `44px` | `0.6rem 1.15rem` | `0.95rem` | `--r-sm` |
| `.btn-lg` | `52px` | `0.8rem 1.5rem` | `1.02rem` | `--r-md` |
| `.btn-small` | `36px` | `0.35rem 0.8rem` | `0.88rem` | `--r-sm` |
| `.icon-btn` | `44px` square, `20px` icon | Not defined in code | Not defined in code | `--r-sm` |
| Toast action | `36px` | Not defined in code | Not defined in code | `8px` |

| State | Treatment |
| :--- | :--- |
| Default | Per variant table above |
| Hover | Per variant table above; `.icon-btn` fills `--surface-2` |
| Focus-visible | `3px solid var(--focus)` outline, `2px` offset (section 12) |
| Active | Moves down `1px` (`translateY(1px)`) |
| Disabled | `opacity: 0.55`, `cursor: not-allowed` |

**Usage notes.** Indigo is the action color; highlighter is reserved for the highlight button on ink and for marking where you are. The toast action button uses highlighter text with border `rgba(255, 255, 255, 0.35)`.

### 10.2 Forms

**Purpose.** Data entry: sign in, onboarding, vault, calendar, study. Source: `frontend/css/components.css` and page CSS.

| Element | Anatomy |
| :--- | :--- |
| `.form-field` | Stacks label and control, gap `0.4rem` |
| Label | `0.9rem`, weight `700` |
| `.input`, `.select`, `.textarea` | Full width, min-height `46px`, padding `0.65rem 0.85rem`, radius `--r-sm`, `1px` border `--border-strong`, background `--surface`, font-size `1rem` |
| `.textarea` | Min-height `96px`, vertical resize |
| Checkbox and radio | `1.15rem` squares, `accent-color: var(--accent)`; task checkboxes `1.3rem` |
| `.course-check` row | Min-height `48px`, padding `0.8rem 0.9rem` |
| Segmented control (vault) | Real radio hidden; pill padding `0.45rem 0.9rem`, radius `999px`, weight `600` |
| Drop zone | `2px` dashed `--border`, radius `--radius`, padding `1.75rem 1rem`, centered text |

| State | Treatment |
| :--- | :--- |
| Default | Border `--border-strong`; placeholder `--muted` at `opacity: 0.8` |
| Hover | Input border becomes `--muted` |
| Focus | Border becomes `--accent`, halo `0 0 0 4px var(--accent-soft)`, no outline |
| Checked | `.course-check` (`:has(input:checked)`) takes accent border and `--accent-soft` fill; segmented pill fills `--accent` with white text |
| Focus-visible (segmented) | Standard `3px` outline on the pill |
| Dragging (drop zone) | Accent border |
| Disabled | Not defined in code |
| Error | Not defined in code as a field treatment; errors surface as status text and toasts |

**Usage notes.** Input text stays `1rem` to stop iOS field zoom. See DS-04 for the weight `600` loading gap.

### 10.3 Cards and surfaces

**Purpose.** Content grouping on paper. Source: `frontend/css/components.css`.

| Element | Anatomy |
| :--- | :--- |
| `.card` | `--surface` background, `1px` `--border`, radius `--r-md`, padding `1.1rem` (`1.35rem` from `640px`), `--shadow-1` |
| Nested card | Drops its shadow, uses `--bg` |
| `.card-head` | Space-between flex row |
| `.card-link` | `44px` tall bold link |
| Quiet inner surfaces | Tasks, vault items, quiz questions, tutor box, source chips, flashcards, deadline cards: `--bg` fill, `1px` `--border`, radius `--radius`; inset on white cards in light mode, darker wells in dark mode |
| Pending vault item | Border switches to dashed |
| `.review` box | Agent results waiting for the student's OK: highlighter border, `8%` highlighter tint (section 7) |

| State | Treatment |
| :--- | :--- |
| Default | Per anatomy table |
| Hover | `.card-link` underlines; card hover lift is not defined in code |
| Focus-visible | Standard `3px` outline on interactive children |
| Active, disabled | Not defined in code |

**Usage notes.** The review box is the one warm surface; reserve it for agent output awaiting confirmation.

### 10.4 Badges, pills and status

**Purpose.** Metadata, filters, and deadline status. Source: `frontend/css/components.css`, `calendar.css`, `vault.css`.

| Element | Anatomy |
| :--- | :--- |
| `.badge` | Radius `999px`, padding `0.25rem 0.7rem`, `--surface-2` fill, `1px` `--border`, muted `0.82rem` bold text |
| `.pill` | Same shape at `0.85rem` regular weight, padding `0.3rem 0.75rem`; `.pill-list` wraps with gap `0.5rem` |
| `.pill-link` | Bold `36px` pill |
| `.pill-remove` | `28px` circle |
| `.status-pill` | `0.78rem` bold, padding `0.2rem 0.6rem`, radius `999px` |

| Status | Fill token | Text token |
| :--- | :--- | :--- |
| Confirmed | `--success-soft` | `--success` |
| Unconfirmed | `--warning-soft` | `--warning` |
| Conflict | `--danger-soft` | `--danger` |

| State | Treatment |
| :--- | :--- |
| Default | Per anatomy and status tables |
| Hover | `.pill-link` border turns accent; `.pill-remove` fills `--danger-soft` |
| Focus-visible | Standard `3px` outline |
| Active, disabled | Not defined in code |

**Usage notes.** Calendar page badges (`.badge-confirmed` and friends) use hardcoded hexes instead of these token pairs (DS-01); prefer the tokenized pills in new work. `.pill-warn` carries its own debt (DS-02).

### 10.5 Navigation and app shells

**Purpose.** Public header, phone shell, desktop shell, and the More sheet. Source: `frontend/css/components.css`, `home.css`.

| Element | Anatomy |
| :--- | :--- |
| `.site-header` | Sticky, `z-index: 50`, glass background (section 7), inner min-height `64px`; section links from `900px`: padding `0.5rem 0.8rem`, radius `8px`, muted bold `0.93rem` |
| `.site-header-ink` | Header variant over the ink hero |
| `.app-topbar` | Phone shell: sticky glass, `z-index: 40`, brand left, page title right in muted bold `0.92rem`, theme button |
| `.tabbar` | Fixed bottom, `z-index: 40`, height `--tabbar-h` plus safe area; five tabs: Home, Vault, Calendar, Study, More; labels `0.72rem` bold muted; icons `22px` inside a `52px` by `30px` pill |
| `.app-sidebar` | From `1024px`: fixed ink, `248px`, `z-index: 40`, padding `1.1rem 0.85rem`; body padding-left equals sidebar width; topbar and tab bar hide |
| Nav groups | Plan, Material, Connect, You |
| `.side-link` | Min-height `40px`, padding `0.45rem 0.6rem`, radius `10px`, gap `0.7rem`, `19px` icons, bold `0.93rem` in `--nav-text` |
| Sidebar foot | Switch theme and Sign out above a `rgba(255, 255, 255, 0.08)` divider |
| `dialog.sheet` (More) | Native dialog, full width up to `560px`, max-height `85vh`, bottom anchored, top radius `--r-lg`, `--shadow-3`, backdrop `rgba(15, 14, 36, 0.55)` with `blur(2px)`, grip `40px` by `4px` |
| `.sheet-link` | 3-column grid tiles: radius `--r-md`, `--surface-2` fill, `22px` icon, bold `0.85rem` |

| State | Treatment |
| :--- | :--- |
| Default | Per anatomy table; body gets bottom padding so content clears the tab bar |
| Hover | Header links fill `--surface-2`; sidebar links fill `--nav-hover` and brighten text |
| Current page (tab bar) | Icon pill fills highlighter yellow with ink icon |
| Current page (sidebar) | Highlighter text on `rgba(255, 212, 59, 0.12)`, `3px` yellow bar at the left edge |
| Current page (sheet) | Tile is highlighter with ink text |
| Focus-visible | Standard `3px` outline; highlighter on ink surfaces |
| Active, disabled | Not defined in code |

**Usage notes.** Current page is announced with `aria-current="page"` in tab bar, sidebar, and sheet; the More button uses `aria-haspopup="dialog"` and `aria-expanded`.

### 10.6 Toasts

**Purpose.** Transient feedback, including Undo. Source: `frontend/css/components.css`, timing in `frontend/js/lib/ui.js`.

| Element | Anatomy |
| :--- | :--- |
| Container | Fixed, `z-index: 1000`, pointer-events none except on the toast; hosted inside the open modal dialog so it renders above the dialog and its backdrop, otherwise on the body; phones: `1rem` insets above the tab bar; from `1024px`: bottom right at `1.5rem` |
| Toast | Ink pill-card, radius `--r-md`, padding `0.8rem 1rem`, max-width `440px`, white `0.93rem` text, `--shadow-2` |
| Status dot | `8px`, before the text: highlighter for info, `#ff8a8f` for error, `#4fd39d` for success |
| Timing | `4500ms` default; `10000ms` when the toast carries an action such as Undo |

| State | Treatment |
| :--- | :--- |
| Entrance | `toast-in 0.3s var(--ease-out)` (section 8) |
| Hover, focus, active, disabled | Not defined in code, except the action button in section 10.1 |

**Usage notes.** The toast is a live region (`role="status"`, `aria-live="polite"`). The longer action timing exists so keyboard and screen reader users can reach Undo.

### 10.7 Dialogs

**Purpose.** Vault item detail, confirmations, and the More sheet (section 10.5). Source: `frontend/css/pages/vault.css`.

| Element | Anatomy |
| :--- | :--- |
| `.vault-dialog` | Native dialog, width `min(760px, 100% - 1.5rem)`, padding `1.25rem`, radius `--radius`, `1px` `--border`, backdrop `rgba(15, 23, 42, 0.55)` |
| Small confirm | Width `440px` |
| Preview frame | `420px` tall, white background |

| State | Treatment |
| :--- | :--- |
| Open | Native dialog top layer, above the z-index scale |
| Backdrop | Per anatomy table; note the sheet scrim differs (DS-03) |
| Hover, active, disabled | Not defined in code |

### 10.8 Tabs

**Purpose.** Sign-in method selection. Source: `frontend/css/pages/auth.css`.

| Element | Anatomy |
| :--- | :--- |
| `.auth-tabs` | 2-column track, gap `0.4rem`, padding `0.25rem`, radius `--r-md`, border `--border`, background `--bg` |
| Tab | Bold text, `role="tab"`, `aria-selected` |

| State | Treatment |
| :--- | :--- |
| Selected | Lifts to `--surface` with `--shadow-1` |
| Unselected | Muted text |
| Hover, active, disabled | Not defined in code |

**Usage notes.** Auth tabs declare fallbacks (`var(--r-md, 10px)`, `var(--bg, transparent)`) that never trigger because the tokens always exist (DS-07).

### 10.9 Tables

**Purpose.** Parsed course outlines; the one table style in the system. Source: `frontend/css/pages/vault.css` (`.outline-table`).

| Element | Anatomy |
| :--- | :--- |
| `.outline-table` | Full width, `0.9rem`, cells padded `0.4rem 0.5rem`, bottom hairline borders, left aligned, top vertical alignment, screen-reader-only caption |

| State | Treatment |
| :--- | :--- |
| Row hover, selected, disabled | Not defined in code |

### 10.10 List rows

**Purpose.** Deadlines, tasks, reminders, activity, vault tree. Source: `components.css` and page CSS.

| Element | Anatomy |
| :--- | :--- |
| `.date-block` | `50px` by `54px`, radius `--r-sm`, `--accent-soft` fill, accent-text `0.75rem` bold label, day number in display font `1.35rem`; deadline titles clamp to 2 lines |
| `.task` | Min-height `52px`, padding `0.75rem 0.85rem`, radius `--r-sm`, `--surface-2` fill |
| Reminder | `--surface-2` box with a `3px` highlighter left rule |
| `.run` (activity) | Bold what-line, muted meta |
| Vault tree button | Min-height `2.25rem`, radius `8px`, `0.92rem` |

| State | Treatment |
| :--- | :--- |
| Checked task | Strikes through in muted |
| Undone activity entry | Strikes through |
| Current folder | Fills `--accent` with white text |
| Hover, active, disabled | Not defined in code beyond the standard focus outline |

### 10.11 Empty and loading states

**Purpose.** Waiting and nothing-yet states. There are no spinners or skeletons.

| Element | Anatomy |
| :--- | :--- |
| Loading | Plain status text in place: "Loading your plan…", "Loading deadlines…", "Loading folders…", "Uploading and filing… the Organizer is reading it." |
| `.status-text` | Muted `0.95rem`, min-height `1.5rem` so layout does not jump |
| `.status-ok`, `.status-error` | Recolor the status text |
| Empty state | A lone status line inside a stack: dashed `--border-strong` border, radius `--r-sm`, padding `1rem`, centered |

| State | Treatment |
| :--- | :--- |
| Loading, empty, error | Per anatomy table |
| Spinner, skeleton | Not defined in code, by rule |

**Usage notes.** The code comment states the rule: every "nothing yet" line reads as an invitation to act. There is no avatar component; people are shown by name and text, and the profile page leads with the name as `h1`.

### 10.12 Icons

**Purpose.** All iconography. Source: inline SVG in `frontend/*.html`.

| Property | Value |
| :--- | :--- |
| Drawing | Hand-drawn paths on a `24x24` viewBox |
| Style | `fill="none"`, `stroke="currentColor"`, `stroke-width="2"`, round line caps and joins, `aria-hidden="true"` |
| Coverage | 397 of 398 inline SVGs; the one exception is the hero lock at `48x48` with stroke-width `4.5` |
| Rendered sizes | `18px` buttons and brand mark; `19px` sidebar links; `20px` icon buttons and vault tree toggle; `21px` quick actions; `22px` tab bar and sheet links |
| Icon font, emoji icons | Not defined in code; none in the app UI |

## 11. Patterns

### 11.1 Homepage

Source: `frontend/css/pages/home.css`.

| Pattern | Treatment |
| :--- | :--- |
| Hero | Ink ruled paper: indigo radial glow top right, `32px` ruled lines, pink margin line, kicker pill (`0.88rem` bold, `rgba(255, 255, 255, 0.06)` fill, `rgba(255, 255, 255, 0.16)` border, `#d9daf2` text), display title up to `4.6rem`, lead in `#cfd0ec`, highlight and on-ink large buttons, muted note in `#a7a8cc` |
| Hero 3D stack | From `960px`, copy plus a CSS-only tilted app window with floating deadline, agent, readiness, and lock cards; sized in `em` against a container query unit (`font-size: calc(100cqw / 36)`) so the stack scales as one object; `perspective: 1400px`, resting tilt `rotateX(16deg) rotateY(-24deg)`, pointer tilt on fine pointers only |
| Sections | `3.5rem` (`5.5rem` desktop) vertical padding; alternate sections on `--surface` with hairline block borders; section heads capped at `40rem` |
| Week timeline | Highlighter dots, swipe-highlighted day names |
| Features | Bento grid with one ink tile (section 5.2) |
| Trust items | Under `2px` ink top rules |
| FAQ | Native details, `28px` circular plus rotating `45deg` when open |
| Closing CTA | Returns to ink ruled paper |
| Footer | Hairline-topped grid: brand, then service status; stacks on phones, 3 columns from `760px` |

### 11.2 App pages

| Pattern | Treatment |
| :--- | :--- |
| Shell | Phone topbar plus tab bar below `1024px`; ink sidebar from `1024px` (section 10.5) |
| Page body | `.page-main` padding per section 5; cards on paper; quiet inner surfaces for rows and items |
| Agent output | Review box (section 10.3) for results awaiting confirmation; Activity log with Undo for completed runs |
| Status communication | Status text in place, toasts for transient feedback (sections 10.6, 10.11) |

## 12. Accessibility

Measured facts from the shipped code. This section reports what the code does; it does not claim a conformance level.

### 12.1 Focus treatment

| Context | Treatment |
| :--- | :--- |
| Links, buttons, inputs, selects, textareas, summaries, tabindex elements | `:focus-visible` outline `3px solid var(--focus)`, `2px` offset |
| Inputs | Outline swapped for accent border plus halo `0 0 0 4px var(--accent-soft)` |
| Ink surfaces | Focus is always highlighter yellow |
| Skip link | On every page: fixed highlighter pill, ink bold text, hidden at `top: -4rem`, slides to `top: 0.75rem` on focus, `z-index: 300` |

### 12.2 Contrast

Ratios computed from the token pairs in section 3 using the WCAG relative luminance formula. AA normal text requires `4.5:1`; AA large text requires `3:1`.

| Pair | Foreground | Background | Ratio | AA normal | AA large |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Light text on `--bg` | `#17153b` | `#f4f5fa` | 15.98:1 | Pass | Pass |
| Light text on `--surface` | `#17153b` | `#ffffff` | 17.40:1 | Pass | Pass |
| Light muted on `--bg` | `#53557a` | `#f4f5fa` | 6.54:1 | Pass | Pass |
| Light muted on `--surface` | `#53557a` | `#ffffff` | 7.12:1 | Pass | Pass |
| Light accent-text on `--bg` | `#4338ca` | `#f4f5fa` | 7.26:1 | Pass | Pass |
| White on light `--accent` | `#ffffff` | `#4f46e5` | 6.29:1 | Pass | Pass |
| White on light `--accent-hover` | `#ffffff` | `#4338ca` | 7.90:1 | Pass | Pass |
| Ink on highlighter | `#17153b` | `#ffd43b` | 12.21:1 | Pass | Pass |
| Light success on `--success-soft` | `#0f7a52` | `#e2f5ec` | 4.71:1 | Pass | Pass |
| Light warning on `--warning-soft` | `#9a5400` | `#fdf0dc` | 5.13:1 | Pass | Pass |
| Light danger on `--danger-soft` | `#c0343a` | `#fde8e8` | 4.71:1 | Pass | Pass |
| Nav text on `--nav-bg` (light) | `#c9caea` | `#17153b` | 10.87:1 | Pass | Pass |
| Dark text on `--bg` | `#eeeef8` | `#0f0e24` | 16.44:1 | Pass | Pass |
| Dark text on `--surface` | `#eeeef8` | `#17163a` | 15.03:1 | Pass | Pass |
| Dark muted on `--bg` | `#a7a8cc` | `#0f0e24` | 8.22:1 | Pass | Pass |
| Dark muted on `--surface` | `#a7a8cc` | `#17163a` | 7.52:1 | Pass | Pass |
| Dark accent-text on `--bg` | `#b8b2ff` | `#0f0e24` | 9.79:1 | Pass | Pass |
| White on dark `--accent` | `#ffffff` | `#5b52ee` | 5.40:1 | Pass | Pass |
| Dark success on `--success-soft` | `#4fd39d` | `#133a33` | 6.63:1 | Pass | Pass |
| Dark warning on `--warning-soft` | `#ffc06b` | `#3a2c16` | 8.38:1 | Pass | Pass |
| Dark danger on `--danger-soft` | `#ff8a8f` | `#3d1b2a` | 6.69:1 | Pass | Pass |
| Highlighter on ink | `#ffd43b` | `#17153b` | 12.21:1 | Pass | Pass |
| Light focus `--accent` on `--bg` | `#4f46e5` | `#f4f5fa` | 5.77:1 | Pass | Pass |
| Dark focus highlighter on dark `--bg` | `#ffd43b` | `#0f0e24` | 13.29:1 | Pass | Pass |

All 24 measured token pairs pass WCAG AA for normal and large text. Ad hoc literals in section 3.3 are not covered by this table; the calendar badge hexes in particular are unmeasured and do not adapt to dark mode (DS-01).

### 12.3 Touch targets

| Target | Size |
| :--- | :--- |
| Buttons, icon buttons, summaries, card links | `44px` minimum |
| Inputs | `46px` |
| Course rows, vault tree toggle | `48px` |
| Large buttons, tasks | `52px` |
| Quick actions | `64px` |
| Exceptions | `.btn-small` and pill links `36px`; sidebar links `40px` (pointer-first surface) |

### 12.4 Motion, text, and semantics

| Treatment | Implementation |
| :--- | :--- |
| Reduced motion | `@media (prefers-reduced-motion: reduce)` kills all transitions and animations with `!important`; hero tilt also checks it in JS |
| Input zoom | `16px` input text prevents iOS zoom |
| Notched phones | `viewport-fit=cover` plus safe-area insets |
| Screen-reader-only text | `.sr-only` utility; `[hidden]` forced `display: none !important` |
| Current page | `aria-current="page"` in tab bar, sidebar, and sheet |
| More button | `aria-haspopup="dialog"`, `aria-expanded` |
| Toasts | `role="status"`, `aria-live="polite"`; action toasts stay `10000ms` |
| Tabs | `role="tab"`, `aria-selected` |
| Icons | `aria-hidden="true"` on decorative inline SVG |

## 13. Voice and content

Microcopy is plain, warm, and second person, written for students: "Sign in with university email", "Free for students. Sign in with a verified email from your university.", "Uploading and filing… the Organizer is reading it.", "All systems running". Agent actions are named and reversible, and the Activity log shows what each agent did with Undo. Privacy is stated in concrete terms: who can see an item (Private, Section, University), that sharing beyond Private passes Moderation first, and that unclear cases go to a person. Empty states invite the next action instead of announcing absence.

| Content rule | Standard |
| :--- | :--- |
| Person and tone | Second person, plain, warm |
| Automated work | Name the agent; state that the action can be undone |
| Privacy | Concrete visibility terms: Private, Section, University |
| Empty states | Invite the next action |
| Punctuation | No em dashes in UI copy or documents; commas, periods, or plain hyphens |

## 14. Usage guidelines

### 14.1 Do

| Guideline | Reason |
| :--- | :--- |
| Use the semantic tokens for every new surface, text, border, and status color, in both themes | Tokens carry light and dark values and measured contrast |
| Mark "where you are" with highlighter yellow and actions with indigo; keep the two jobs separate | The two-color job split is the system identity |
| Keep controls at least `44px` tall and input text at `1rem` | Touch targets and iOS zoom behavior in section 12 |
| Use Bricolage Grotesque for headings, display numbers, and the wordmark; Atkinson for everything else | Display and UI family split in section 4 |
| Draw icons as `24x24` stroke SVGs at stroke-width `2` with round caps, sized `18px` to `22px` by context | Icon system in section 10.12 |
| Write status and empty-state copy as a next action, and name the agent behind automated work | Voice standard in section 13 |
| Test both themes, including focus color on ink surfaces | Focus flips by theme and surface (section 9) |

### 14.2 Do not

| Guideline | Reason |
| :--- | :--- |
| Do not hardcode status hexes like the calendar badges; use the success, warning, and danger token pairs | Hardcoded hexes break dark mode (DS-01) |
| Do not use yellow for primary actions or indigo for current-page marking | Keeps the two color jobs separate |
| Do not add spinners or skeleton screens; loading is status text in place | Loading rule in section 10.11 |
| Do not use em dashes in UI copy or documents | Content standard in section 13 |
| Do not introduce a new radius, shadow, or breakpoint without a reason | Existing sets: `10px`, `14px`, `22px`, `999px`; breakpoints in section 5.1 |
| Do not put instructions for the general public in product documents | The README and docs describe the product; the user guide teaches students to use it |

## 15. Known inconsistencies and technical debt

Recorded honestly so future work can converge them. Severity reflects user impact and maintenance cost, not effort.

| ID | Issue | Location | Severity | Recommendation |
| :--- | :--- | :--- | :--- | :--- |
| DS-01 | Calendar status badges use hardcoded `#16a34a`, `#d97706`, `#dc2626` and do not adapt to dark mode, while tokenized status pills exist for the same job | `calendar.css`; pills in `components.css` | Medium | Replace badge hexes with the success, warning, and danger token pairs |
| DS-02 | `.pill-warn` keeps border `#b45309` in dark mode, only text changes to `#fbbf24`; it keys off `[data-theme="dark"]` only, missing the device-setting dark path | `vault.css` | Medium | Tokenize the warning pill and cover both dark paths |
| DS-03 | Dialog backdrops differ: sheet `rgba(15, 14, 36, 0.55)`, vault dialog `rgba(15, 23, 42, 0.55)` | `components.css`, `vault.css` | Low | Converge on one scrim value, ideally a token |
| DS-04 | Font weight `600` declared 3 times but Atkinson loaded only at `400` and `700` | Segmented control, vault item title button, flashcard summary | Low | Load weight `600` or change declarations to `700` |
| DS-05 | `.footer-note` styles remain although the footer note element was removed | `home.css`, `index.html` | Low | Delete the orphan rule |
| DS-06 | `.hidden` defined identically in two page stylesheets | `calendar.css`, `study.css` | Low | Move to `base.css` once |
| DS-07 | Auth tabs declare fallbacks (`var(--r-md, 10px)`, `var(--bg, transparent)`) that never trigger | `auth.css` | Low | Drop the dead fallbacks |
| DS-08 | Ad hoc radii `3px`, `5px`, `6px`, `8px`, `9px`, `12px` sit outside the radius tokens | Small markers, hero illustration | Low | Map to tokens where the visual change is acceptable; keep hero `em` radii |
| DS-09 | 17 inline `style` attributes: 7 hero illustration custom properties (`--z`, `--w`, `--p`), the rest one-off alignment fixes | `frontend/*.html` | Low | Keep hero properties; move alignment fixes into CSS classes |
| DS-10 | No spacing scale token and no modular type scale token; values are per component | All stylesheets | Medium | Introduce spacing and type tokens when the next broad UI pass happens; document values here until then |

Also worth knowing: `--paper` is referenced once (by `--bg`); `--nav-text`, `--nav-text-strong`, `--nav-hover`, and `--accent-contrast` have no dark overrides, which is correct for the always-ink sidebar.

## 16. Related documents

| Document | Contents |
| :--- | :--- |
| [User Guide](USER-GUIDE.md) | Student-facing guide to using lockedin |
| [Product Requirements](PRD.md) | Problem, vision, personas, modules, and scope |
| [Architecture](ARCHITECTURE.md) | System design, tenancy, and security model |
| [AI Agents](AI-AGENTS.md) | All 36 specified agents and the 15 implemented |

## 17. Change log

| Version | Date | Change |
| :--- | :--- | :--- |
| 1.0 | 2026-12-11 | Initial exact-value design reference, audited from shipped frontend CSS and HTML |
| 1.1 | 2026-12-11 | Restructured to professional design-system documentation format: document control, table of contents, numbered sections, token and component specification tables, measured contrast table, tracked technical debt register. No design values changed |
