# lockedin Design System

The exact design and style reference for lockedin, taken from the shipped frontend code. Every value in this document exists in `frontend/css/` or `frontend/*.html`; where a value is repeated ad hoc instead of tokenized, that is stated plainly.

**Canonical sources**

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

## Design idea

The system is built on three named colors, stated in the header comment of `base.css`:

- **Ink** `#17153b` and **paper** `#f4f5fa` are the base.
- **Highlighter yellow** `#ffd43b` marks where you are: active navigation, the brand mark, text selection, and focus in dark mode.
- **Indigo** `#4f46e5` is for actions: primary buttons, links, checked and selected states.

The visual metaphor is a student's notebook. Ink panels carry ruled-paper lines, the hero has a pink margin line, day names sit on a highlighter swipe, and reminders carry a yellow left rule. Everything after the hero stays quiet: paper background, white cards, hairline borders.

Mobile first. Layout grows from a single column, and every control is at least `44px` tall.

## Brand

| Element | Exact treatment |
| :--- | :--- |
| Wordmark | Lowercase `lockedin`, Bricolage Grotesque `800`, `1.2rem`, letter-spacing `-0.03em`, gap `0.55rem` from the mark (`.brand`) |
| Brand mark | `30px` square, radius `9px`, background `#ffd43b`, ink lock glyph at `18px` (`.brand-mark`) |
| Lock glyph | Inline SVG, `viewBox="0 0 24 24"`, `fill="none"`, `stroke="currentColor"`, `stroke-width="2"`, round caps and joins; body rect `x=5 y=11 w=14 h=10 rx=2.5`, shackle path `M8 11V7.5a4 4 0 0 1 8 0V11` |
| Favicon | `frontend/icons/favicon.svg`: `64x64` viewBox, yellow rounded square `rx=19.2` in `#FFD43B`, ink `#17153B` lock at stroke-width `2.4` scaled `1.6` |
| Browser theme color | `#17153b` on all 14 pages |
| Tagline | "Your whole semester, locked in." |
| Hero headline | "Start this semester locked in." in the current homepage copy; the page title pairs the wordmark with the tagline |

The pitch deck uses the same palette (navy `#17153B`, lavender `#F4F5FA`, indigo `#4F46E5`, yellow `#FFD43B`) and the same two type families, so deck and webapp are one system. Where they could differ, the webapp values in this document are canonical.

## Color tokens

Defined in `frontend/css/base.css` under `:root`, with dark overrides under `:root[data-theme="dark"]` and inside `@media (prefers-color-scheme: dark)`.

### Brand constants (same in both themes)

| Token | Value | Role |
| :--- | :--- | :--- |
| `--ink` | `#17153b` | Base ink, nav background in light mode, text on yellow |
| `--paper` | `#f4f5fa` | Light background base |
| `--highlighter` | `#ffd43b` | Where you are: active nav, brand mark, selection, dark focus |

### Semantic tokens

| Token | Light | Dark | Role |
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
| `--nav-hover` | `rgba(255, 255, 255, 0.07)` | same (not overridden) | Sidebar link hover fill |

### Ad hoc colors (not tokenized)

These appear as literals in page CSS. They are part of the shipped look, but they are not tokens and some do not adapt to dark mode.

| Value | Where | Note |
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

## Typography

Loaded on all 14 pages from Google Fonts with `display=swap`:

```text
Atkinson Hyperlegible Next: wght 400;700
Bricolage Grotesque: opsz 12..96, wght 600..800
```

| Token | Stack |
| :--- | :--- |
| `--font-ui` | `"Atkinson Hyperlegible Next", "Atkinson Hyperlegible", system-ui, -apple-system, "Segoe UI", Roboto, sans-serif` |
| `--font-display` | `"Bricolage Grotesque", var(--font-ui)` |

Rules from `base.css` and components:

| Element | Family | Size | Weight | Line height | Letter spacing |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Body | UI | `1rem` | `400` | `1.55` | normal |
| `h1` | Display | `clamp(1.6rem, 1.2rem + 1.8vw, 2.25rem)` | `700` | `1.15` | `-0.015em` |
| `h2` | Display | `1.2rem` | `700` | `1.15` | `-0.015em` |
| `h3` | Display | `1.05rem` | `700` | `1.15` | `-0.015em` |
| `h4` | Display | inherits body size | `700` | `1.15` | `-0.015em` |
| Hero title `.hero-title` | Display | `clamp(2.6rem, 1.6rem + 5vw, 4.6rem)` | `800` | `0.98` | `-0.04em`, plus `font-variation-settings: "opsz" 96` |
| Section head `h2` | Display | `clamp(1.8rem, 1.3rem + 2vw, 2.7rem)` | `800` | `1.15` | `-0.03em` |
| CTA `h2` | Display | `clamp(2rem, 1.4rem + 3vw, 3.4rem)` | `800` | `1.15` | `-0.035em` |
| Dashboard greeting | Display | `clamp(1.9rem, 1.3rem + 2.4vw, 2.8rem)` | `800` | `1.15` | `-0.03em` |
| Auth panel title | Display | `2.2rem` | `800` | `1.05` | `-0.03em` |
| Brand wordmark | Display | `1.2rem` | `800` | normal | `-0.03em` |
| Lead `.lead` | UI | `1.08rem`, max `62ch`, muted | `400` | `1.55` | normal |
| Page intro `.page-intro` | UI | inherits, max `60ch`, muted | `400` | `1.55` | normal |
| Button | UI | `0.95rem` (`1.02rem` large, `0.88rem` small) | `700` | `1.2` | normal |
| Form label | UI | `0.9rem` | `700` | `1.55` | normal |
| Input text | UI | `1rem` (stops iOS field zoom) | `400` | normal | normal |
| Badge | UI | `0.82rem` | `700` | `1.4` | normal |
| Pill | UI | `0.85rem` | `400` (`700` for pill links) | `1.55` | normal |
| Status pill | UI | `0.78rem` | `700` | `1.55` | normal |
| Sidebar link | UI | `0.93rem` | `700` | `1.55` | normal |
| Sidebar group label | UI | `0.78rem`, color `#8e90bd` | `700` | `1.55` | normal |
| Tab bar label | UI | `0.72rem` | `700` | `1.55` | normal |
| Toast | UI | `0.93rem` | `400` | `1.55` | normal |
| Inline `code` | inherits UI | `0.92em`, padding `0.1em 0.35em`, radius `6px`, background `--surface-2` | inherits | inherits | normal |

Observed weights in CSS: `700` is the workhorse (34 declarations), `800` is display emphasis (8), `600` appears 3 times (segmented control, vault item title button, flashcard summary), `400` appears twice as an explicit reset. Note that Atkinson is only loaded at `400` and `700`, so the three `600` declarations render with the nearest loaded weight or synthetic bolding depending on browser. Bricolage is loaded as a variable range `600..800`.

Headings use `text-wrap: balance` and `margin: 0 0 0.5rem`. Paragraphs use `margin: 0 0 0.75rem`. Links are `--accent-text` with `text-underline-offset: 0.18em`. Text selection is highlighter yellow with ink text. Body text is antialiased (`-webkit-font-smoothing: antialiased`) with transparent tap highlight.

There is no modular type scale token. Sizes are chosen per component; the recurring steps are `0.78rem`, `0.82rem`, `0.85rem`, `0.88rem`, `0.9rem`, `0.92rem`, `0.93rem`, `0.95rem`, `1rem`, `1.05rem`, `1.08rem`, `1.2rem`, plus the fluid display clamps above.

## Spacing, layout, and breakpoints

There is no spacing scale token. Spacing is written per component in `rem`, and the recurring rhythm is:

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
| Tab bar height | `--tabbar-h: 64px`, plus `env(safe-area-inset-bottom)` |

Breakpoints actually used (all `min-width` except one):

| Breakpoint | Uses | What changes |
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

Grid patterns: `.grid-2` is `repeat(auto-fit, minmax(260px, 1fr))` and `.grid-3` is `repeat(auto-fit, minmax(220px, 1fr))` from `640px`. The homepage bento is 6 columns from `760px`: vault tile spans 4 by 2, tracker and study span 2, section and people span 3. The vault layout is `270px` tree plus fluid content from `860px`, with the tree sticky at `top: 5rem` (`2.25rem` from `1024px`).

## Shape, borders, and shadows

| Token | Value | Used for |
| :--- | :--- | :--- |
| `--r-sm` | `10px` | Buttons, inputs, icon buttons, date blocks, reminders, tasks |
| `--r-md` | `14px` | Cards, large buttons, toasts, sheet links, mini cards, review box |
| `--r-lg` | `22px` | Auth card and panel, bento tiles, top corners of the More sheet |
| `--radius` | `var(--r-sm)` | Alias used by calendar, study, and vault page CSS (11 uses) |
| Pill radius | `999px` | Badges, pills, status pills, segmented options, tab icon, sheet grip, hero kicker |
| Circle | `50%` | Toast dot, FAQ toggle, pill remove, timeline dots, progress ring |

Ad hoc radii outside the tokens: `8px` (toast action, site links, tree buttons, tree highlight), `9px` (brand mark), `12px` (quick action icon), `6px` (inline code, mini deadline tag), `5px` (tick box), `3px` (auth point marker, sidebar active bar end). The hero illustration uses `em` radii so it scales as one object.

Borders are `1px solid` almost everywhere, in `--border` for quiet edges and `--border-strong` for inputs and dashed empty states. Exceptions: `2px` for the drop zone dashed border, timeline rules, and trust list top rules; `3px` for the reminder left rule in highlighter yellow and the sidebar active bar.

| Token | Light | Dark | Used for |
| :--- | :--- | :--- | :--- |
| `--shadow-1` | `0 1px 2px rgba(23, 21, 59, 0.06), 0 1px 1px rgba(23, 21, 59, 0.03)` | `0 1px 2px rgba(0, 0, 0, 0.4)` | Cards, quick actions, mini cards |
| `--shadow-2` | `0 18px 40px -18px rgba(23, 21, 59, 0.28), 0 2px 6px rgba(23, 21, 59, 0.06)` | `0 18px 40px -18px rgba(0, 0, 0, 0.7)` | Auth card, toasts, vault bento tile |
| `--shadow-3` | `0 40px 80px -30px rgba(23, 21, 59, 0.45)` | `0 40px 80px -30px rgba(0, 0, 0, 0.8)` | More sheet |

Component shadows outside the tokens: primary button `0 1px 0 rgba(255, 255, 255, 0.18) inset, 0 6px 16px -8px rgba(79, 70, 229, 0.8)`; highlight button `0 10px 24px -12px rgba(255, 212, 59, 0.9)`; tab bar `0 -8px 24px -18px rgba(23, 21, 59, 0.35)`; input focus halo `0 0 0 4px var(--accent-soft)`.

## Gradients and texture

| Treatment | Exact value | Where |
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

## Motion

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

## Theme behavior

- Explicit choice wins. The toggle writes `light` or `dark` to `localStorage` under the key `lockedin_theme` and sets `data-theme` on the root element (`frontend/js/lib/ui.js`, duplicated in `frontend/js/pages/home.js` so the homepage stays free of Firebase).
- With no saved choice, `@media (prefers-color-scheme: dark)` applies the dark tokens to `:root:not([data-theme="light"])`, and the toggle reads the device setting to decide the next theme.
- Every page runs an inline head script before CSS paints: it reads `lockedin_theme` and sets `data-theme`, so there is no flash of the wrong theme.
- `color-scheme: light` or `dark` is set with the tokens so scrollbars and form controls match.
- Focus color flips with theme: indigo `#4f46e5` in light, highlighter `#ffd43b` in dark. On ink surfaces (hero, ink header, CTA, sidebar) focus is always highlighter yellow.
- The theme toggle is a moon icon button labelled "Switch light or dark theme" in the topbar and public header, a "Switch theme" sidebar row, and a "Theme" button in the More sheet.

## Components

### Buttons

Base `.btn`: inline-flex, centered, gap `0.5rem`, min-height `44px`, padding `0.6rem 1.15rem`, radius `--r-sm`, `1px` transparent border, weight `700`, size `0.95rem`, line-height `1.2`. Icons inside are `18px`. Pressed state moves down `1px`. Disabled is `opacity: 0.55` with `cursor: not-allowed`. `touch-action: manipulation` removes tap delay.

| Variant | Background | Text | Border | Hover |
| :--- | :--- | :--- | :--- | :--- |
| `.btn-primary` | `--accent` | `#ffffff` | transparent | `--accent-hover` |
| `.btn-secondary` | `--surface` | `--text` | `--border-strong` | `--surface-2` |
| `.btn-ghost` | transparent | `--muted` | `--border` | `--surface-2` fill, `--text` |
| `.btn-danger` | transparent | `--danger` | `currentColor` | `--danger-soft` fill |
| `.btn-highlight` (home) | `#ffd43b` | `--ink` | transparent | `#ffca0a` |
| `.btn-on-ink` (home) | transparent | `#ffffff` | `rgba(255, 255, 255, 0.28)` | `rgba(255, 255, 255, 0.08)` fill |

Sizes: `.btn-lg` is min-height `52px`, padding `0.8rem 1.5rem`, size `1.02rem`, radius `--r-md`. `.btn-small` is min-height `36px`, padding `0.35rem 0.8rem`, size `0.88rem`. `.icon-btn` is a `44px` square with a `20px` icon, transparent until hover fills `--surface-2`. The toast action button is min-height `36px`, radius `8px`, highlighter text, border `rgba(255, 255, 255, 0.35)`.

### Forms

`.form-field` stacks label and control with gap `0.4rem`. Labels are `0.9rem` weight `700`. Inputs, selects, and textareas share `.input`, `.select`, `.textarea`: full width, min-height `46px`, padding `0.65rem 0.85rem`, radius `--r-sm`, `1px` border `--border-strong`, background `--surface`, font-size `1rem`. Textarea min-height is `96px` with vertical resize. Placeholder is `--muted` at `opacity: 0.8`. Hover border becomes `--muted`. Focus border becomes `--accent` with halo `0 0 0 4px var(--accent-soft)` and no outline.

Checkboxes and radios are `1.15rem` squares with `accent-color: var(--accent)`. Task checkboxes are larger at `1.3rem`. The course picker row `.course-check` is min-height `48px`, padding `0.8rem 0.9rem`, and when checked (`:has(input:checked)`) takes an accent border and `--accent-soft` fill. The segmented control in the vault hides the real radio and styles the pill: padding `0.45rem 0.9rem`, radius `999px`, weight `600`; checked fills `--accent` with white text; focus-visible draws the standard `3px` outline on the pill. The drop zone is a `2px` dashed `--border` box, radius `--radius`, padding `1.75rem 1rem`, centered text, accent border while dragging.

### Cards and surfaces

`.card`: `--surface` background, `1px` `--border`, radius `--r-md`, padding `1.1rem` (`1.35rem` from `640px`), `--shadow-1`. A card inside a card drops its shadow and uses `--bg`. `.card-head` is a space-between flex row; `.card-link` is a `44px` tall bold link that underlines on hover.

Quiet inner surfaces (tasks, vault items, quiz questions, tutor box, source chips, flashcards, deadline cards) use `--bg` fill with a `1px` `--border` and radius `--radius`, so they read as inset on white cards in light mode and as darker wells in dark mode. Pending vault items switch the border to dashed. The review box (agent results waiting for the student's OK) is the one warm surface: highlighter border and an `8%` highlighter tint.

### Badges, pills, and status

`.badge`: radius `999px`, padding `0.25rem 0.7rem`, `--surface-2` fill, `1px` `--border`, muted `0.82rem` bold text. `.pill` is the same shape at `0.85rem` regular weight with padding `0.3rem 0.75rem`; `.pill-list` wraps them with gap `0.5rem`. `.pill-link` is a bold `36px` pill whose border turns accent on hover. `.pill-remove` is a `28px` circle that fills `--danger-soft` on hover.

Deadline status pills `.status-pill` are `0.78rem` bold, padding `0.2rem 0.6rem`, radius `999px`, in three tokenized pairs: confirmed `--success-soft` with `--success`, unconfirmed `--warning-soft` with `--warning`, conflict `--danger-soft` with `--danger`. Calendar page badges (`.badge-confirmed` and friends) use the hardcoded hexes listed under ad hoc colors instead; prefer the tokenized pills in new work.

### Navigation and shell

Public pages use `.site-header`: sticky, `z-index: 50`, glass background, inner min-height `64px`. Section links appear from `900px`: padding `0.5rem 0.8rem`, radius `8px`, muted bold `0.93rem`, hover fills `--surface-2`. Over the ink hero the header switches to `.site-header-ink`.

App pages have two shells. On phones: a sticky glass `.app-topbar` (`z-index: 40`) with brand left, page title right in muted bold `0.92rem`, and the theme button; plus a fixed bottom `.tabbar` (`z-index: 40`, height `--tabbar-h` plus safe area) with five tabs: Home, Vault, Calendar, Study, More. Tab labels are `0.72rem` bold muted; icons are `22px` inside a `52px` by `30px` pill that fills highlighter yellow with ink icon on the current page. Body gets bottom padding so content clears the tab bar.

From `1024px` the topbar and tab bar hide and a fixed ink `.app-sidebar` (`248px`, `z-index: 40`, padding `1.1rem 0.85rem`) takes over; body padding-left equals the sidebar width. Nav groups are Plan, Material, Connect, You. Links `.side-link` are min-height `40px`, padding `0.45rem 0.6rem`, radius `10px`, gap `0.7rem`, `19px` icons, bold `0.93rem` in `--nav-text`. Hover fills `--nav-hover` and brightens text. The current page is highlighter text on `rgba(255, 212, 59, 0.12)` with a `3px` yellow bar at the left edge. The sidebar foot holds Switch theme and Sign out above a `rgba(255, 255, 255, 0.08)` divider.

The More sheet is a native `dialog.sheet`: full width up to `560px`, max-height `85vh`, anchored to the bottom, top radius `--r-lg`, `--shadow-3`, backdrop `rgba(15, 14, 36, 0.55)` with `blur(2px)`, grip `40px` by `4px`. Inside, destinations sit in a 3-column grid of `.sheet-link` tiles (radius `--r-md`, `--surface-2` fill, `22px` icon, bold `0.85rem`); the current page tile is highlighter with ink text.

### Toasts

Fixed container, `z-index: 100`, pointer-events none except on the toast itself. On phones it spans `1rem` insets above the tab bar; from `1024px` it anchors bottom right at `1.5rem`. The toast is an ink pill-card: radius `--r-md`, padding `0.8rem 1rem`, max-width `440px`, white `0.93rem` text, `--shadow-2`, with an `8px` status dot before the text: highlighter for info, `#ff8a8f` for error, `#4fd39d` for success. It is a live region (`role="status"`, `aria-live="polite"`).

### Dialogs, tabs, tables

Vault dialogs `.vault-dialog` are native dialogs, width `min(760px, 100% - 1.5rem)` (`440px` for the small confirm), padding `1.25rem`, radius `--radius`, `1px` `--border`, backdrop `rgba(15, 23, 42, 0.55)`. Preview frames are `420px` tall with a white background.

Sign-in method tabs `.auth-tabs`: a 2-column track, gap `0.4rem`, padding `0.25rem`, radius `--r-md`, border `--border`, background `--bg`. The selected tab lifts to `--surface` with `--shadow-1`; unselected text is muted. Both are bold, with `role="tab"` and `aria-selected`.

The one table style is `.outline-table` for parsed course outlines: full width, `0.9rem`, cells padded `0.4rem 0.5rem`, bottom hairline borders, left aligned, top vertical alignment, screen-reader-only caption.

### Lists and rows

Deadline rows pair text with a `.date-block`: `50px` by `54px`, radius `--r-sm`, `--accent-soft` fill, accent-text `0.75rem` bold label, day number in display font `1.35rem`. Titles clamp to 2 lines. Task rows `.task` are min-height `52px`, padding `0.75rem 0.85rem`, radius `--r-sm`, `--surface-2` fill; checked tasks strike through in muted. Reminders are `--surface-2` boxes with a `3px` highlighter left rule. Activity entries `.run` show a bold what-line, muted meta, and strike through when undone. Vault tree buttons are min-height `2.25rem`, radius `8px`, `0.92rem`; the current folder fills `--accent` with white text.

### Empty and loading states

There are no spinners or skeletons. Loading is plain status text in place: "Loading your plan…", "Loading deadlines…", "Loading folders…", "Uploading and filing… the Organizer is reading it." `.status-text` is muted `0.95rem` with min-height `1.5rem` so layout does not jump; `.status-ok` and `.status-error` recolor it. A lone status line inside a stack becomes an empty state: dashed `--border-strong` border, radius `--r-sm`, padding `1rem`, centered. The code comment states the rule: every "nothing yet" line reads as an invitation to act.

There is no avatar component. People are shown by name and text; the profile page leads with the name as `h1`.

### Icons

All icons are inline SVG, hand-drawn paths on a `24x24` viewBox: `fill="none"`, `stroke="currentColor"`, `stroke-width="2"`, round line caps and joins, `aria-hidden="true"`. This holds for 397 of 398 inline SVGs in the HTML; the one exception is the hero lock at `48x48` with stroke-width `4.5`. Rendered sizes by context: `18px` in buttons and the brand mark, `19px` in sidebar links, `20px` in icon buttons and the vault tree toggle, `21px` in quick actions, `22px` in tab bar and sheet links. No icon font, no emoji icons in the app UI.

### Accessibility treatment

- Focus: `:focus-visible` on links, buttons, inputs, selects, textareas, summaries, and tabindex elements draws `outline: 3px solid var(--focus)` with `2px` offset. Inputs swap the outline for the accent border plus soft halo.
- Skip link on every page: fixed, highlighter pill with ink bold text, hidden at `top: -4rem`, slides to `top: 0.75rem` on focus, `z-index: 300`.
- Touch targets: `44px` minimum for buttons, icon buttons, summaries, and card links; `46px` inputs; `48px` course rows and vault tree toggle; `52px` large buttons and tasks; `64px` quick actions. Small exceptions are `.btn-small` and pill links at `36px` and sidebar links at `40px` (pointer-first surface).
- `16px` input text prevents iOS zoom. `viewport-fit=cover` plus safe-area insets handle notched phones.
- `.sr-only` utility for screen-reader-only text; `[hidden]` is forced `display: none !important`.
- Current page is announced with `aria-current="page"` in tab bar, sidebar, and sheet; the More button uses `aria-haspopup="dialog"` and `aria-expanded`.

### Z-index scale

Only four values exist: `40` for app topbar, tab bar, and sidebar; `50` for the public site header; `100` for toasts; `300` for the skip link. Native dialogs render in the top layer above all of these.

## Homepage patterns

The hero is ink ruled paper: indigo radial glow top right, `32px` ruled lines, pink margin line, kicker pill (`0.88rem` bold, `rgba(255, 255, 255, 0.06)` fill, `rgba(255, 255, 255, 0.16)` border, `#d9daf2` text), display title up to `4.6rem`, lead in `#cfd0ec`, highlight and on-ink large buttons, muted note in `#a7a8cc`. From `960px` it splits into copy plus the 3D semester stack: a CSS-only tilted app window with floating deadline, agent, readiness, and lock cards, sized in `em` against a container query unit (`font-size: calc(100cqw / 36)`) so the whole stack scales as one object, `perspective: 1400px`, resting tilt `rotateX(16deg) rotateY(-24deg)`, pointer tilt on fine pointers only.

Below the hero the page stays quiet: sections at `3.5rem` (`5.5rem` desktop) vertical padding, alternate sections on `--surface` with hairline block borders, section heads capped at `40rem`. The week reads as a timeline with highlighter dots and swipe-highlighted day names. Features are a bento grid with one ink tile. Trust items sit under `2px` ink top rules. FAQ is native details with a `28px` circular plus that rotates `45deg` when open. The closing CTA returns to ink ruled paper. The footer is a hairline-topped grid: brand, then service status; it stacks on phones and becomes 3 columns from `760px`.

## Voice in the interface

Microcopy is plain, warm, and second person, written for students: "Sign in with university email", "Free for students. Sign in with a verified email from your university.", "Uploading and filing… the Organizer is reading it.", "All systems running". Agent actions are named and reversible, and the Activity log shows what each agent did with Undo. Privacy is stated in concrete terms: who can see an item (Private, Section, University), that sharing beyond Private passes Moderation first, and that unclear cases go to a person. Empty states invite the next action instead of announcing absence.

## Do and do not

Do:

- Use the semantic tokens for every new surface, text, border, and status color, in both themes.
- Mark "where you are" with highlighter yellow and actions with indigo. Keep the two jobs separate.
- Keep controls at least `44px` tall and input text at `1rem`.
- Use Bricolage Grotesque for headings, numbers that act as display, and the wordmark; Atkinson for everything else.
- Draw icons as `24x24` stroke SVGs at stroke-width `2` with round caps, sized `18px` to `22px` by context.
- Write status and empty-state copy as a next action, and name the agent behind automated work.
- Test both themes, including focus color on ink surfaces.

Do not:

- Do not hardcode status hexes like the calendar badges; use the success, warning, and danger token pairs so dark mode works.
- Do not use yellow for primary actions or indigo for current-page marking.
- Do not add spinners or skeleton screens; loading is status text in place.
- Do not use em dashes in UI copy or documents. Use commas, periods, or plain hyphens.
- Do not introduce a new radius, shadow, or breakpoint without a reason; the existing sets are `10px`, `14px`, `22px`, `999px` and the breakpoint list above.
- Do not put instructions for the general public in product documents. The README and docs describe the product; the user guide teaches students to use it.

## Known inconsistencies in the current code

Recorded honestly so future work can converge them:

- Calendar status badges use hardcoded `#16a34a`, `#d97706`, `#dc2626` and do not adapt to dark mode, while components.css has tokenized status pills for the same job.
- `.pill-warn` in `vault.css` keeps border `#b45309` in dark mode and only changes text to `#fbbf24`; it also keys off `[data-theme="dark"]` only, so it misses the device-setting dark path.
- Dialog backdrops differ: sheet `rgba(15, 14, 36, 0.55)`, vault dialog `rgba(15, 23, 42, 0.55)`.
- Font weight `600` is declared 3 times but Atkinson is loaded only at `400` and `700`.
- `.footer-note` styles remain in `home.css` although the footer note element was removed from `index.html`.
- `.hidden` is defined identically in both `calendar.css` and `study.css`.
- Auth tabs declare fallbacks (`var(--r-md, 10px)`, `var(--bg, transparent)`) that never trigger because the tokens always exist.
- `--paper` is referenced once (by `--bg`); `--nav-text`, `--nav-text-strong`, `--nav-hover`, and `--accent-contrast` have no dark overrides, which is correct for the always-ink sidebar but worth knowing.
- Ad hoc radii `3px`, `5px`, `6px`, `8px`, `9px`, `12px` sit outside the radius tokens, mostly in small markers and the hero illustration.
- 17 inline `style` attributes exist in HTML: 7 are hero illustration custom properties (`--z`, `--w`, `--p`), the rest are one-off alignment fixes.
