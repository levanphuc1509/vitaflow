# VitaFlow Design System (`DESIGN_SYSTEM.md`)

> **Inspired by:** [`awesome-design-md`](https://github.com/VoltAgent/awesome-design-md) & `ui-ux-pro-max` interface craftsmanship standards  
> **Scope:** `vitaflow_web/` (PC Responsive Web & Mobile Web `m/`) and shared brand guidelines for future `vitaflow_app/`

---

## 1. Visual Theme & Brand Philosophy

**VitaFlow Boutique & Clinic** combines **Clinical Precision** with **Quiet Wellness Luxury**. Every screen immediately communicates which role boundary is active (`manager`, `coach`, or `member`) through strictly segregated color atmospheres—reinforcing server-side RBAC and health-data privacy at a glance.

- **Aesthetic Direction:** Boutique Pilates & S-Line Wellness Studio — sunlit surfaces, warm mineral neutrals, tactile card elevation, crisp geometric typography, and zero visual clutter.
- **Density & Rhythm:** Breathable card grids on PC (`max-w-[1440px]`, collapsible `260px` → `78px` icon rail) paired with native-grade thumb-zone ergonomics on Mobile (`m-hdr` sticky glass bar + `m-nav` 5/6-slot dock + bottom sheets).
- **Privacy-by-Design Visual Cues:** Consent toggles (`ai_consent`, `coach_share_consent`), reference-only body metric badges (`WHR`, `WHtR`), and privacy-locked media (`blur-lock`) always carry calm, transparent visual indicators.

---

## 2. Brand Identity & SVG Logo System

Assets live in `vitaflow_web/frontend/static/images/` (served at `/static/images/*`):

| Asset | ViewBox | Role & Behavior | Primary Placement |
|---|---|---|---|
| `logo-mark.svg` | `0 0 40 40` | Sculpted geometric **V** + vitality spark + ascending **soft energy wave**. Exposes `<g id="vf-mark">` with `currentColor` (`fill` & `stroke`) for automatic role coloring; standalone root defaults to `#006039` (light) / `#34D399` (dark tab favicon). | App Sidebar (`layout.html`), Mobile Header & Drawer (`m/layout.html`), Footer, Error page, Favicon & Apple Touch Icon (`base.html`, `m/base.html`). |
| `logo-full.svg` | `0 0 212 48` | Rolex Emerald emblem badge + Champagne Gold energy wave + custom geometric vector wordmark **VITAFLOW** (`#11241C` + `#006039`) + `BOUTIQUE & CLINIC` descriptor (`#8A6A28`). Font-independent vector paths ensure pixel-identical rendering across Windows, macOS, iOS, and Android. | Public Landing Header (`public/landing.html`, `m/public/landing.html`), Auth Card (`auth/login.html`, `m/auth/login.html`), Legal Header (`public/legal.html`), App Connect (`public/connect.html`). |

### Embedding Pattern for Role-Adaptive `currentColor`
```html
<!-- Adapts automatically to text-white, text-primary, text-rolex, etc. -->
<svg class="w-6 h-6 text-current" viewBox="0 0 40 40" fill="none" aria-hidden="true">
  <use href="{{ url_for('static', filename='images/logo-mark.svg') }}#vf-mark"></use>
</svg>
```

---

## 3. Role-Aware Color Palette & Design Tokens

VitaFlow defines CSS RGB channel variables (`--primary`, `--accent`, `--canvas`, etc.) on `body.theme-{role}` so Tailwind alpha modifiers (`bg-primary/15`, `border-line/80`) work seamlessly.

### 3.1 Manager (`body.theme-manager` — Executive Operations)
> **Mood:** Authoritative, composed, clinical heritage (Rolex Emerald + Champagne Gold). Strictly operational—never displays private member health/diet records.

| Semantic Token | Hex | RGB Variable | Usage |
|---|---|---|---|
| **Primary (`managerGreen` / `rolex`)** | `#006039` | `0 96 57` | Primary CTAs, active nav pill, brand headers |
| **Primary Dark (`rolex-dark`)** | `#004628` | `0 70 40` | Button hover/gradient start, high-contrast labels |
| **Accent (`managerGold` / `champagne`)** | `#C5A059` | `197 160 89` | Notification count badges, VIP/Combo pills, executive highlights |
| **Accent Dark (`champagne-dark`)** | `#8A6A28` | `138 106 40` | Accessible gold text on light backgrounds |
| **Canvas (`--canvas`)** | `#F4F6F5` | `244 246 245` | App viewport background |
| **Soft Tint (`--soft` / `rolex-soft`)** | `#E6F2EC` | `230 242 236` | Ghost buttons, icon badges, subtle hover fills |
| **Surface Low / High** | `#EBF0ED` / `#E1E8E4` | `235 240 237` / `225 232 228` | Input backgrounds, segmented track, secondary wells |
| **Ink / Muted / Line** | `#141D19` / `#5A6760` / `#DCE3DF` | `20 29 25` / `90 103 96` / `220 227 223` | Body copy, secondary metadata, hairline borders |

### 3.2 Coach (`body.theme-coach` — Dynamic Studio Coaching)
> **Mood:** Energetic, warm, action-oriented kinetic guidance (Coral Orange on warm alabaster `#FAF9F6`).

| Semantic Token | Hex | RGB Variable | Usage |
|---|---|---|---|
| **Primary (`coachOrange`)** | `#FF5A36` | `255 90 54` | Check-in QR actions, active nav, meal/body scoring CTAs |
| **Primary Dark** | `#E6411E` | `230 65 30` | Gradient start, text badges, hover emphasis |
| **Accent** | `#F59E0B` | `245 158 11` | Streak highlights, mobile center QR FAB gradient |
| **Canvas (`--canvas`)** | `#FAF9F6` | `250 249 246` | Warm studio canvas reducing eye strain under gym lighting |
| **Soft Tint (`--soft`)** | `#FFE4DC` | `255 228 220` | Ghost buttons, active filter chips, coach tags |
| **Surface Low / High** | `#F5F3EE` / `#E8E3DA` | `245 243 238` / `232 227 218` | Form fields, student list wells |
| **Ink / Muted / Line** | `#1C1917` / `#57534E` / `#E7E2DA` | `28 25 23` / `87 83 78` / `231 226 218` | Warm stone typography and dividers |

### 3.3 Member (`body.theme-member` — Boutique Self-Care & Wellness)
> **Mood:** Uplifting, feminine, supportive wellness (Blossom Pink `#F472B6` + Soft Lavender `#A78BFA` on blush `#FAF5F5`, paired with WCAG-compliant deep rose/violet text accents for crisp legibility).

| Semantic Token | Hex | RGB Variable | Usage |
|---|---|---|---|
| **Brand Pink (`memberPink`)** | `#F472B6` | `244 114 182` | Signature decorative gradients, progress bars, wellness highlights |
| **Brand Lavender (`memberLavender`)** | `#A78BFA` | `167 139 250` | AI Coach dual-stream accents, mobile hero & FAB gradients |
| **Interactive Primary / Dark** | `#D23284` / `#B10E6B` | `210 50 132` / `177 14 107` | High-contrast accessible buttons, active nav, focus rings |
| **Interactive Accent** | `#8455EF` | `132 85 239` | CTA gradient end (`#B10E6B` → `#D23284` → `#8455EF`), chat bubbles |
| **Canvas (`--canvas`)** | `#FAF5F5` | `250 245 245` | Soft rose-ivory viewport background |
| **Soft Tint (`--soft`)** | `#FFD9E4` | `255 217 228` | Ghost buttons, streak pills, gentle notifications |
| **Surface Low / High** | `#F7F2F2` / `#ECE7E7` | `247 242 242` / `236 231 231` | Input fields, card sub-containers |
| **Ink / Muted / Line** | `#1C1B1C` / `#574048` / `#DEBECE` | `28 27 28` / `87 64 72` / `222 190 206` | Crisp plum-tinted ink and soft borders |

### 3.4 Semantic Status Tokens
- **Success / Active:** `#10B981` (bg `#D1FAE5`, text `#047857`) — Valid membership, check-in pass, toast success.
- **Warning / Expiring:** `#F59E0B` (bg `#FEF3C7`, text `#B45309`) — Expiring package (≤7 days), coach feedback banner, toast warning.
- **Danger / Error:** `#E11D48` / `#DC2626` (bg `#FEE2E2`, text `#B91C1C`) — Expired package, destructive action, toast error.
- **Info / Diamond Tier:** `#0284C7` (bg `#E0F2FE`, text `#0369A1`) — Diamond rank badge, neutral system tips.

---

## 4. Typography System

- **Heading & UI Display (`font-head`):** `"Plus Jakarta Sans", Inter, sans-serif`
- **Body & Dense Data (`font-body`):** `"Plus Jakarta Sans", Inter, system-ui, sans-serif`
- **Iconography:** Google `Material Symbols Outlined` (`wght 450`, `opsz 24`; active states switch to `'FILL' 1`).

| Scale | Size / Line-Height | Weight & Tracking | Usage |
|---|---|---|---|
| **Hero Display** | `30px–48px` (`1.15`) | `800 ExtraBold`, `-0.025em` | Public landing hero headline |
| **Page Title (`h1`)** | `18px–24px` (`1.25`) | `700–800`, `-0.015em` | Sticky topbar title, Auth heading |
| **Section Header (`h2`)** | `16px–20px` (`1.3`) | `700–800`, `-0.01em` | Dashboard section headers, modal titles |
| **KPI Metric** | `24px–30px` (`1.1`) | `800 ExtraBold`, `-0.02em` | `ui.stat()` numbers, target kcal, VietQR totals |
| **Body Default** | `14px–15px` (`1.55`) | `400–500` | General descriptions, feed posts, chat messages |
| **Mobile Input** | `16px` (`1.4`) | `500–600` | Mandatory on `.is-mobile .input` to prevent iOS Safari auto-zoom |
| **Label / Eyebrow** | `10px–12px` (`1.2`) | `700–800`, `+0.08em..0.18em` | Uppercase role badges, form `.lbl`, status `.pill` |

---

## 5. Geometry, Spacing, Radius & Elevation

### 5.1 Border Radius Scale
| Token / Class | Value | Component Mapping |
|---|---|---|
| `rounded-lg` | `0.5rem` (8px) | Segmented tab buttons, compact tags, QR quiet-zone inner box |
| `rounded-xl` / `.btn` / `.input` | `0.85rem` (13.6px) | Buttons, text inputs, selects, sidebar `.nav-link`, logo badge |
| `rounded-2xl` / `.card` | `1.25rem` (20px) | Standard content cards, meal/workout items, toast alerts (`1rem`) |
| `rounded-3xl` / `.modal-panel` | `1.4rem–1.5rem` (22–24px) | Auth cards, AI Coach hub containers, PC modals, Mobile bottom sheets (`1.5rem 1.5rem 0 0`) |
| `rounded-full` | `9999px` | `.pill`, `.avatar`, `.icon-btn`, `.chip`, Mobile center QR `.fab` |

### 5.2 Elevation & Shadow Hierarchy
1. **Level 0 — Recessed Well:** `bg-surf-low` with `1px solid rgb(var(--line) / 0.6)`, no shadow (inputs, filter tracks).
2. **Level 1 — Resting Card (`.card`):** `0 2px 12px rgb(0 0 0 / 0.035)` + `1px solid rgb(var(--line) / 0.75)`.
3. **Level 2 — Interactive Card Hover:** `0 10px 26px -6px rgb(0 0 0 / 0.075)` + `border-color: rgb(var(--primary) / 0.28)` + subtle `-1px` lift on pointer devices (`@media (hover: hover)`).
4. **Level 3 — Stitch Role Glow & Primary CTA:** `.stitch-glow` (`0 8px 30px rgb(var(--primary) / 0.08)`); `.btn:hover` (`0 6px 18px rgb(var(--btn) / 0.2)`).
5. **Level 4 — Floating Overlays (`.toast`, `.hover-card`, `.modal-panel`):** `0 12px 32px rgb(0 0 0 / 0.12)` for toasts up to `0 25px 60px rgb(0 0 0 / 0.25)` + `backdrop-filter: blur(4px)` for modals/sheets.

### 5.3 Layout & Whitespace Rhythm
- **PC Shell:** `260px` fixed left sidebar (`78px` when `html.sidebar-collapsed` is toggled), `64px` (`h-16`) sticky frosted topbar (`bg-white/90 backdrop-blur-xl`), main container `p-4 sm:p-7 max-w-[1440px]`.
- **Mobile Shell (`body.is-mobile`):** Sticky `.m-hdr` (`min-height: 3.75rem` + `env(safe-area-inset-top)`), `.m-main` (`1rem` horizontal padding + bottom clearance for dock), fixed `.m-nav` (`4.6rem` + `env(safe-area-inset-bottom)`).
- **Card Internal Padding:** `p-4` (`16px`) on mobile / compact lists; `p-5` to `p-6` (`20px–24px`) on desktop KPI and section cards; section vertical rhythm `space-y-5` (`20px`) or `gap-5`.

---

## 6. Micro-Interactions, Focus & Scrollbar Standards

- **Tactile Press & Smooth Transitions:** Interactive controls (`.btn`, `.icon-btn`, `.nav-link`, `.tab`, `.chip`, `[data-ai-chip]`) use `200ms cubic-bezier(0.22, 1, 0.36, 1)` transitions and tactile press feedback (`transform: scale(0.98)` on `:active`).
- **Keyboard Accessibility (`:focus-visible`):** Every button, link, tab, and form control displays a crisp role-colored ring:
  - Buttons / Links: `outline: 2px solid rgb(var(--primary)); outline-offset: 2px`
  - Inputs / Selects / Textareas: `background: #fff; border-color: rgb(var(--primary)); box-shadow: 0 0 0 3px rgb(var(--primary) / 0.16)`
- **Refined Scrollbars:** Thin `6px` scrollbar with transparent track and pill-shaped `rgb(var(--line))` thumb (`scrollbar-width: thin`), darkening subtly on hover while horizontal mobile `.chips` hide scrollbars cleanly.
- **Reduced Motion Compliance:** `@media (prefers-reduced-motion: reduce)` disables all non-essential transforms, smooth scrolling, and animations immediately.

---

## 7. Standard UI State Patterns

### 7.1 Loading & AI Generation States
- **Standard Form Submit (`app.js`):** Automatically sets `form[data-submitting="true"]`, `aria-busy="true"`, `aria-disabled="true"`, and prepends `.submit-spinner` (`1em` rotating dual-arc ring inheriting `currentColor`) to prevent duplicate POSTs while preserving button width. Opt out with `data-no-loading`.
- **Async AI & Swap Actions (`nutrition.js`, `ai_coach.js`):** Buttons triggering AI/offline plan generation or exercise/meal swaps toggle `.is-loading` (inline `.submit-spinner` + contextual label such as *"Đang tạo gợi ý…"*), disabling repeat clicks until the JSON response resolves.

### 7.2 Empty State (`ui.empty(icon, text)`)
- Centered calm container (`py-10 px-4 text-center text-muted`) featuring a soft tonal `48px` (`w-12 h-12 rounded-2xl bg-soft/70 text-primary-dark/70`) icon badge and concise Vietnamese guidance copy (`text-sm max-w-xs mx-auto`), avoiding harsh error colors when a list simply has no items yet.

### 7.3 Toast Notifications (`#toasts` & `VitaFlow.toast(msg, type)`)
- **Position:** Top-right stack on PC (`top-4 right-4 w-[min(92vw,380px)] z-[200]`); top-center safe-area stack on Mobile.
- **Variants:**
  - `.toast-success` (`check_circle`, `#10B981` left accent)
  - `.toast-error` (`error`, `#E11D48` left accent)
  - `.toast-warning` (`warning`, `#F59E0B` left accent)
  - `.toast-info` (`info`, `rgb(var(--primary))` left accent)
- **Behavior:** `role="status"`, smooth `slide-in` entrance (`240ms`), auto-dismisses cleanly after `4–5s`.

---

## 8. Implementation Guardrails (Do's & Don'ts)

- **DO** preserve `{{ ui.csrf() }}` / `csrf_token()` on every `<form method="post">` and `X-CSRF-Token` on every `fetch` POST.
- **DO** use `url_for('static', ...)` and semantic role CSS tokens (`bg-primary`, `text-primary-dark`, `bg-soft`, `bg-canvas`) rather than hardcoding another role's hex inside shared partials.
- **DON'T** expose health metrics, meal logs, or progress photos in `manager/*` templates.
- **DON'T** remove stable DOM hooks tested by mobile/PC suites (`#sidebar-collapse-btn`, `.m-nav`, `.fab`, `#checkin-root`, `#shop-data`, `data-web-only`).
