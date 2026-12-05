> **Read `HANDOFF.md` first.** This spec was written independently of the other three and
> contains defects corrected in HANDOFF.md §3. Where they disagree, HANDOFF.md wins.

# Frontend / Design Spec — Packers Playoff Rooting Guide

> Section owner: frontend/design. Audience: Codex (implementing agent). All contrast ratios below were computed with the WCAG 2.x relative-luminance formula, not estimated. Working scratch file with the calculator: `/home/claude/wcag/contrast.py` (plus `c2.py`, `c3.py`, `c4.py`).

---

## 0. Design thesis (read this first)

The site answers one question in under three seconds on a phone in a kitchen on Sunday morning: **what do I want to happen today?**

The visual language is the **broadcast lower-third / chyron**, not the SaaS card kit. That means:

- **Bands, not cards.** Each matchup is a full-bleed horizontal band with a 3px colored leading edge and near-zero radius. No identical rounded boxes, no soft grey drop shadows. Depth comes from background steps and a 2px gold top-rule, the way a chyron is built.
- **Type is the graphic.** Heavy condensed caps for team abbreviations and the word OVER. Everything else is quiet.
- **The hero's device is the interval, not the glow.** A huge probability number with a gradient behind it is the generic default. Here the number sits above a literal, to-scale range bar showing the disagreement between sources. The honesty *is* the design.
- **One bold thing per screen.** Hero: the number + interval. Rooting guide: the OVER bands. Everything else (schedule, NFC table) is deliberately plain tabular work.

All-caps is restricted to the display tier (hero label, section headlines, team abbreviations) because broadcast graphics genuinely are all caps. Small UI labels, help text, and status strings are **sentence case**. Rank numerals (1, 2, 3) appear in the rooting guide because that list truly is a ranking by leverage — they encode information, not decoration. They appear nowhere else.

---

## 1. Tech stack

### Recommendation: build-time-rendered static HTML via Jinja2, hand-written CSS, ~3KB of progressive-enhancement JS. No client framework, no npm, no bundler.

The hourly GitHub Action already fetches and writes JSON. **Have the same Action render `index.html` from a Jinja2 template with the data baked into the markup, and commit both.** Rendering is one more step in a script that already exists.

```
.github/workflows/refresh.yml   (cron: '7 * * * *')
  └─ python -m src.fetch      → data/snapshot.json  (+ data/history.json)
  └─ python -m src.render     → index.html, data/snapshot.json committed
site/
  templates/index.html.j2     Jinja2
  static/app.css              one stylesheet, ~10KB
  static/app.js               one module, ~3KB, type="module", deferred by nature
  static/fonts/*.woff2        two self-hosted subsets
```

**Why this and not the alternatives:**

| Option | Verdict |
|---|---|
| **Jinja2 + vanilla (recommended)** | One language for pipeline and templates. Zero Node toolchain for a solo owner to maintain. Content is in the HTML source → perfect LCP, works with JS off, nothing to hydrate. A coding agent handles `{{ }}` templates and plain CSS with near-zero failure modes. |
| 11ty / Eleventy | Good second choice and a legitimate pick if the owner prefers JS end-to-end. Costs a `package.json`, `node_modules`, and a second runtime in CI for no capability this site needs. Choose only if the data pipeline is already Node. |
| Astro | Fine output, but its value is islands/components for app-like UI. Here it adds a build config, a dependency tree that needs upkeep across a season, and a toolchain an agent can misconfigure. Overkill. |
| SvelteKit | Wrong tool. Needs an adapter for static output, introduces routing and a component compiler for a single-page document. |
| React (CRA/Vite/Next) | Strongly advise against. A client-side React app fetching JSON on mount is the one architecture that *guarantees* the flash of empty content this spec is required to prevent, and adds 40–130KB of JS to render text that never changes between hourly builds. |

### How the page loads the JSON and avoids a flash of empty content

**It does not load JSON on the client at all for the primary content.** Every number in the hero, rooting guide, schedule, and NFC table is interpolated into the HTML at build time. First paint is final paint. CLS is structurally 0 because there is no post-load content injection.

Three details that make this airtight:

1. **Timestamps render twice-safe.** The template emits a complete, correct absolute time; JS only *rewrites* the text node to a relative string. Nothing is ever empty.
   ```html
   <time id="refreshed" datetime="2026-12-04T18:07:00Z">Dec 4, 2026 at 1:07 PM ET</time>
   ```
2. **Staleness is computed both places.** The template bakes in `data-refreshed-utc`; JS compares to `Date.now()` and may *add* a warning. If JS is off, the absolute timestamp is still visible and the user can judge for themselves.
3. **The one genuine client-side need — history chart — is also server-rendered.** Emit an inline `<svg>` `<polyline>` from the history array in the Jinja template. No charting library, no canvas, no JS, ~1.5KB of markup. (Guidance from the `dataviz` skill applies to its styling: single series, sparse axis, annotate the two or three games that moved the line most.)
4. **`data/snapshot.json` stays published** at a stable URL even though the page doesn't fetch it, because it is the contract the Action writes and makes the site debuggable. Optional nicety: a tiny `fetch` on `visibilitychange` that compares `generated_at` and shows a non-blocking "newer data available — reload" pill. Purely additive; never blocks paint.

JS does exactly four things, all after paint: relative timestamps + local-time tooltip, staleness escalation, `<details>` nothing (native), count-up on the hero number, and optional refresh-available check. If `app.js` 404s the site is fully functional.

---

## 2. Design system

### 2.1 Palette

Anchored on the Packers' dark green `#203731` and gold `#FFB612`. The page background goes **darker than the official green** (`#0B1A14`) so that `#203731` is available as a mid-tone surface and team-color slab, which is what gives the chyron its depth. Gold is reserved almost entirely for one job: *this is what you want to happen*.

**Backgrounds**

| Token | Hex | Role |
|---|---|---|
| `--bg` | `#0B1A14` | page |
| `--surface` | `#11261D` | bands, cards |
| `--surface-2` | `#173226` | raised / expanded detail, table header |
| `--green-mid` | `#203731` | official Packers green; GB's own team slab, hero band |
| `--bar-track` | `#20402F` | swing-bar and interval-bar troughs (1.39:1 on surface — reads as a container, intentionally quiet) |
| `--neutral-fill` | `#2B3A33` | "doesn't matter" rows (desaturated, visibly non-gold) |

**Text — every pair measured**

| Token | Hex | on `--bg` #0B1A14 | on `--surface` #11261D | on `--surface-2` #173226 | on `--green-mid` #203731 | Use |
|---|---|---|---|---|---|---|
| `--ink-0` | `#FFFFFF` | **17.92:1** | **15.92:1** | **13.81:1** | **12.71:1** | display type, team abbreviations |
| `--ink-1` | `#F2F7F4` | **16.54:1** | **14.70:1** | **12.75:1** | **11.73:1** | headings, primary body |
| `--ink-2` | `#C6D6CC` | **11.85:1** | **10.53:1** | **9.14:1** | **8.41:1** | **default body text** |
| `--ink-3` | `#9BB0A4` | **7.80:1** | **6.93:1** | **6.01:1** | **5.53:1** | secondary labels, kickoff times |
| `--ink-4` | `#7E948A` | **5.54:1** | **4.92:1** | 4.27:1 ✗ | 3.93:1 ✗ | tertiary only, ≥16px, **never on surface-2 or green-mid** |
| `--gold` | `#FFB612` | **10.20:1** | **9.06:1** | **7.86:1** | **7.23:1** | the root-for signal, key numbers |
| `--gold-bright` | `#FFC845` | **11.60:1** | **10.31:1** | **8.94:1** | **8.23:1** | focus ring, hover, hero number |
| `--gold-dim` | `#C98A0A` | **6.08:1** | **5.40:1** | **4.68:1** | 4.31:1 ✗ | de-emphasized gold; AA at normal size except on green-mid |
| `--ink-on-gold` | `#0B1A14` | — | — | — | **10.20:1 on `#FFB612`** | text inside gold fills/buttons |

Every token above `--ink-4` clears **AAA (7:1)** for normal text on `--bg` and `--surface`. Body copy default (`--ink-2`) is **10.53:1 on surface** — far past AA, which is deliberate: this page gets read outdoors and on a phone at an angle.

Two hard rules recorded here so the implementing agent doesn't drift: `--ink-4` is forbidden on `--surface-2` (4.27:1) and `--green-mid` (3.93:1). `--gold-dim` is forbidden on `--green-mid` (4.31:1).

**Semantic / status**

| Token | Hex | on `--bg` | on `--surface` | on `--surface-2` | Role |
|---|---|---|---|---|---|
| `--win` | `#5FD39A` | **9.62:1** | **8.55:1** | **7.41:1** | W results, clinched |
| `--loss` | `#F2808C` | **7.03:1** | **6.25:1** | **5.42:1** | L results, eliminated |
| `--live` | `#FF6B5B` | **6.40:1** | **5.69:1** | **4.94:1** | in-progress marker |
| `--warn` | `#FFD166` | **12.43:1** | **11.04:1** | **9.58:1** | staleness banner, caution |
| `--against` | `#8A9BA8` | **6.26:1** | **5.56:1** | 4.82:1 | negative-swing **bar fill** |
| `--against-text` | `#9FB3C2` | **8.28:1** | **7.36:1** | **6.38:1** | negative-swing **text** |

The diverging pair is deliberately **gold vs. steel-blue**, not gold vs. red. Gold-against-red sits on the long-wavelength axis and collapses under deuteranopia and protanopia; gold-against-blue separates cleanly for every common form of color vision deficiency. `--win`/`--loss` stay green/pink-red because they are *always* accompanied by a literal "W" or "L" glyph, so they never carry meaning alone.

Staleness banner: `--warn` `#FFD166` fill with `#0B1A14` text = **12.43:1**. Subtle variant: `#FFD166` text on `#3A2A08` = **9.62:1**.

**Lines and structure**

| Token | Hex | Ratio | Role |
|---|---|---|---|
| `--border-strong` | `#4C7A5E` | **3.63:1 on bg / 3.22:1 on surface** | meaningful boundaries, input/control edges — clears WCAG 1.4.11 (3:1 non-text) |
| `--hairline` | `#2A4A3A` | 1.82:1 / 1.62:1 | decorative dividers only (no information encoded) |
| `--hairline-2` | `#355C46` | 2.36:1 / 2.10:1 | table row rules |
| `--focus` | `#FFC845` | **11.60:1 on bg / 8.94:1 on surface-2** | focus ring outer |

**Focus ring must be a dual ring.** `#FFC845` on gold is 1.14:1 — invisible on a gold chip. Spec: `outline: 2px solid var(--ink-on-gold); box-shadow: 0 0 0 4px var(--focus);` so a dark inner ring and a gold outer ring guarantee ≥3:1 against *any* background on the page, including team-color slabs.

**Swing-bar magnitude ramp** (non-text; all clear 3:1 against surface, so the bar is perceivable as a graphic on its own)

| Step | Hex | vs `--surface` | vs `--bg` |
|---|---|---|---|
| `--swing-1` (negligible) | `#6E8F7E` | 4.47:1 | 5.03:1 |
| `--swing-2` (slight) | `#9C9A4E` | 5.42:1 | 6.10:1 |
| `--swing-3` (meaningful) | `#C9A21A` | 6.57:1 | 7.39:1 |
| `--swing-4` (big) | `#FFB612` | 9.06:1 | 10.20:1 |
| `--swing-5` (huge) | `#FFD166` | 11.04:1 | 12.43:1 |

The ramp runs desaturated-green → gold, so intensity reads as "how much does this matter" and the hue shift reinforces the length. **Color intensity is never the only encoding** — see §4.

### 2.2 Dark-first, and whether to ship light mode

**Ship dark only.** Three reasons, in order of weight: (1) the dark green field *is* the brand — a light version is a different product, not a theme; (2) it doubles the surface a solo owner has to keep correct through a season of tweaks; (3) the real motivation for light mode here is sunlight legibility, and that is better solved by keeping body text at ≥9:1 (done) than by inverting.

Do implement two cheap system-preference responses:

```css
@media (prefers-contrast: more) {
  :root { --ink-2: var(--ink-1); --hairline: var(--border-strong); --hairline-2: var(--border-strong); }
}
@media (forced-colors: active) {
  .band { border: 1px solid CanvasText; }
  .swing__fill { forced-color-adjust: none; background: Highlight; }
  .team-chip { border: 1px solid CanvasText; }
}
```

**Light-mode token appendix** (only if the owner later insists; all measured, all AA+):

| Pair | Ratio |
|---|---|
| `#0B1A14` on `#F4F2EC` | **16.00:1** |
| `#203731` on `#F4F2EC` | **11.35:1** |
| `#2A4A3A` on `#F4F2EC` | **8.77:1** |
| `#7A5A00` on `#F4F2EC` (gold substitute — raw `#FFB612` on light is only 1.76:1 and must never be used as light-mode text) | **5.70:1** |
| `#8A6508` on `#F4F2EC` | **4.75:1** |

### 2.3 Typography

Two families, both **SIL Open Font License**, both self-hosted from the repo (no Google Fonts CDN — avoids a third-party request, a DNS lookup on the critical path, and sending visitor IPs to a third party).

- **Display — Big Shoulders Display** (OFL; Google Fonts / `@fontsource/big-shoulders-display` / github.com/googlefonts/big-shoulders). Variable 100–900. Condensed, athletic, American signage lineage. Chosen over Oswald and Bebas Neue specifically because those two are the condensed defaults that make a page look templated; Big Shoulders has more character in the terminals and a proper weight axis. **Use only at ≥24px** — it is a display face and gets muddy small.
- **Text & data — IBM Plex Sans** (OFL; github.com/IBM/plex). Excellent at 13–18px, genuine tabular figures, neutral enough to stay out of the display face's way. The broadcast precedent is exactly this: condensed name plate, clean grotesque for the stat line.

Avoid entirely: NFL Proxima/Endzone, ESPN's Benton/Gotham cuts, DIN, Trade Gothic Bold Condensed No. 20 — all proprietary, and the last three are the actual broadcast faces people are tempted to substitute.

```css
--font-display: 'Big Shoulders Display', 'Arial Narrow', system-ui, sans-serif;
--font-text: 'IBM Plex Sans', system-ui, -apple-system, Segoe UI, sans-serif;
```

**Type scale** — a modular ~1.25 scale for text, with display sizes fluid via `clamp()` so the hero stays glanceable on a 360px phone without a media query.

| Token | Size | Face / weight | Use |
|---|---|---|---|
| `--fs-hero` | `clamp(4.5rem, 24vw, 8.5rem)` | Display 800, `line-height:.82`, `letter-spacing:-.02em` | the playoff-odds number |
| `--fs-display-1` | `clamp(2rem, 7vw, 3.25rem)` | Display 700, caps, `ls:.01em` | "Who to root for" |
| `--fs-display-2` | `clamp(1.5rem, 5vw, 2rem)` | Display 700, caps | section headlines |
| `--fs-team` | `clamp(1.75rem, 8vw, 2.5rem)` | Display 800, caps, `ls:.02em` | team abbreviations in bands |
| `--fs-over` | `clamp(.875rem, 3.5vw, 1.125rem)` | Display 700, caps, `ls:.18em` | the word OVER |
| `--fs-stat` | `clamp(1.75rem, 6vw, 2.5rem)` | Display 700, `tnum` | secondary big numbers (division %, seed) |
| `--fs-lg` | `1.125rem` | Text 400 | lead paragraph |
| `--fs-base` | `1rem` | Text 400, `lh:1.55` | body |
| `--fs-sm` | `.875rem` | Text 400/500 | kickoff times, table cells |
| `--fs-xs` | `.75rem` | Text 500, `ls:.04em` | status pills, axis labels, footnotes |

Line length capped at **68ch** for prose (`--measure: 68ch`). Every numeral that can change gets `font-variant-numeric: tabular-nums` so count-ups and odds ticks don't reflow.

### 2.4 Spacing, radii, elevation

Spacing is a 4px base with a doubling-ish ramp — enough steps to be useful, few enough that an agent won't invent new ones.

```
--s-1: 4px   --s-2: 8px   --s-3: 12px  --s-4: 16px  --s-5: 24px
--s-6: 32px  --s-7: 48px  --s-8: 64px  --s-9: 96px
```

Section rhythm: `--s-7` between sections on mobile, `--s-9` on desktop. Band internal padding: `--s-4` mobile, `--s-5` desktop.

**Radii — deliberately near-zero.** Broadcast graphics are hard-edged; uniform 12px radius on everything is the SaaS-kit tell.

```
--r-0: 0        /* bands, bars, table cells, section edges */
--r-1: 2px      /* the only radius on structural elements */
--r-pill: 999px /* status pills and the seed-ladder marker only */
```

**Elevation — no soft grey shadows anywhere.** Depth is built from three devices, in this order of preference:
1. **Background step** (`--bg` → `--surface` → `--surface-2`).
2. **A leading edge**: `box-shadow: inset 3px 0 0 <team color>` on a band; `border-top: 2px solid var(--gold)` on the hero and on the rooting-guide section.
3. **An inset hairline**: `box-shadow: inset 0 1px 0 rgb(255 255 255 / .04)`.

One permitted literal shadow, for the sticky header only, to separate it while scrolling: `0 1px 0 var(--hairline), 0 8px 24px rgb(0 0 0 / .45)`.

---

## 3. Layout and responsive strategy

Single column, **left-aligned** throughout (centered text collapses the scannability that a ranked list needs). Container `max-width: 56rem` for content, with rooting-guide bands breaking out to full viewport width below 600px so they read as chyrons rather than boxes.

**Breakpoints — three, named by what changes, not by device.**

```css
--bp-wide:  600px;  /* band goes from stacked to single-line; hero gains a side rail */
--bp-split: 900px;  /* schedule and NFC picture sit side by side */
--bp-max:  1280px;  /* container caps; no further changes */
```

Everything is mobile-first (`min-width` queries only). Use `clamp()` and `grid-template-columns: repeat(auto-fit, minmax(...))` so the two intermediate widths need almost no explicit rules.

### 3.1 Mobile (375px) — primary target

```
┌─────────────────────────────────────┐
│ ▍Scoreboard watching           ≡    │ sticky 52px, gold top rule
├─────────────────────────────────────┤
│                                     │
│  GREEN BAY PACKERS         9–4      │ display-2 / stat
│                                     │
│   87%                               │ fs-hero, gold-bright, lh .82
│   chance to make the playoffs       │ fs-base, ink-2
│                                     │
│   84 ├──────────●──────────┤ 91     │ interval bar, to scale
│   consensus of 5 models · 7 pt spread
│   ⌄ see each source                 │ <details>
│                                     │
│  ┌──────────────┬──────────────────┐│
│  │ NFC North    │ Seed right now   ││
│  │ 62%          │ 3                ││ 2-up grid, surface
│  └──────────────┴──────────────────┘│
│                                     │
│  1  2 [3] 4  5  6  7 ╎ out          │ seed ladder, gold marker
│  ▁▁ ▃▃ ██ ▅▅ ▂▂ ▁▁ ▁▁               │ per-seed probability bars
│                                     │
│  Next three                         │
│  Sun 1:00 PM   at Chicago     71%   │
│  Dec 14        vs Detroit     44%   │
│  Dec 21        at Minnesota   55%   │
│                                     │
│  Updated 23 minutes ago             │ <time>, tap for exact
└─────────────────────────────────────┘

   WHO TO ROOT FOR                      display-1, gold
   Week 15 · 6 of 13 games move
   Green Bay's odds

┌─────────────────────────────────────┐
│▍1              Live · 2nd 7:41      │  ← 3px live edge
│                                     │
│   ███ CAR       OVER       ATL ███  │  fs-team
│   Panthers                 Falcons  │  fs-xs ink-3
│   ↑ root for                        │  fs-xs gold + glyph
│                                     │
│   −5        0              +5       │  shared axis
│   ·········│███████████████▌        │
│                        +3.1 points  │  fs-stat, gold
│                                     │
│   ⌄ If Atlanta wins: −2.4 points    │  <details>
└─────────────────────────────────────┘
┌─────────────────────────────────────┐
│▍2              Sunday 1:00 PM       │
│   ███ NO        OVER       TB  ███  │
│   ...                               │
└─────────────────────────────────────┘
          ⋮
┌─────────────────────────────────────┐
│▍—              Sunday 4:25 PM       │  neutral-fill band
│   ███ NYG  ·  vs  ·  WAS   ███      │  no OVER, no gold
│   Doesn't change Green Bay's odds   │  ink-3
└─────────────────────────────────────┘

   PACKERS SCHEDULE                     accordion-free table
┌─────────────────────────────────────┐
│ W 1  Sep 7   at CHI    W 27–13      │
│ ...                                 │
│ ·    Dec 14  vs DET    44% to win   │
└─────────────────────────────────────┘

   NFC PLAYOFF PICTURE
┌─────────────────────────────────────┐
│ 1 ███ PHI   11–2   99%              │
│ 2 ███ SF    10–3   97%              │
│ 3 ███ GB     9–4   87%   ← you      │  gold left edge + marker
│ ...                                 │
│ 7 ███ ARI    7–6   41%              │
│ ╌╌╌╌╌╌╌ playoff cut line ╌╌╌╌╌╌╌╌╌ │  dashed, labeled
│ – ███ SEA    7–6   33%              │
└─────────────────────────────────────┘

   ODDS THIS SEASON                     inline SVG, server-rendered
┌─────────────────────────────────────┐
│100                            ╭──   │
│                      ╭───╮╭───╯     │
│ 50  ╭──╮╭────╮───────╯    ╰╯        │
│  0 ─╯  ╰╯                           │
│    W1        W7           W15       │
└─────────────────────────────────────┘

   Not affiliated with or endorsed by
   the NFL or any NFL team. A fan
   project. Odds from <sources>.
```

### 3.2 Desktop (≥900px)

```
┌───────────────────────────────────────────────────────────────────────────────┐
│ ▍Scoreboard watching        Root for   Schedule   NFC picture   History       │
├───────────────────────────────────────────────────────────────────────────────┤
│ ═══ 2px gold rule ═════════════════════════════════════════════════════════   │
│                                               ┌──────────────┬─────────────┐  │
│  GREEN BAY PACKERS   9–4                      │ NFC North    │ Seed now    │  │
│                                               │ 62%          │ 3           │  │
│    87%                                        ├──────────────┴─────────────┤  │
│    chance to make the playoffs                │ 1  2 [3] 4  5  6  7 ╎ out  │  │
│                                               │ ▁▁ ▃▃ ██ ▅▅ ▂▂ ▁▁ ▁▁      │  │
│    84 ├─────────────●──────────┤ 91           ├────────────────────────────┤  │
│    consensus of 5 models · 7 pt spread        │ Next three                 │  │
│    ⌄ see each source                          │ Sun 1:00  at CHI      71%  │  │
│                                               │ Dec 14    vs DET      44%  │  │
│  Updated 23 minutes ago                       │ Dec 21    at MIN      55%  │  │
│                                               └────────────────────────────┘  │
└───────────────────────────────────────────────────────────────────────────────┘

  WHO TO ROOT FOR                                    Week 15 · 6 games matter

┌───────────────────────────────────────────────────────────────────────────────┐
│▍1  ███ CAR  Panthers      OVER      Falcons  ATL ███ │·····│██████████▌ +3.1 │
│    Live · 2nd quarter 7:41          root for CAR ↑   │ −5   0        +5      │
├───────────────────────────────────────────────────────────────────────────────┤
│▍2  ███ NO   Saints        OVER      Buccaneers TB ███│·····│██████▌     +2.0 │
│    Sunday 1:00 PM                   root for NO  ↑   │                       │
├───────────────────────────────────────────────────────────────────────────────┤
│▍—  ███ NYG  Giants         vs       Commanders WAS ██│      │               — │
│    Sunday 4:25 PM     Doesn't change Green Bay's odds│                       │
└───────────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────┬─────────────────────────────────────────────┐
│ PACKERS SCHEDULE                │ NFC PLAYOFF PICTURE                         │
│ (full season table)             │ (seeds 1–7 + cut line + in the hunt)        │
└─────────────────────────────────┴─────────────────────────────────────────────┘

┌───────────────────────────────────────────────────────────────────────────────┐
│ ODDS THIS SEASON  (full-width inline SVG, annotated at the 2–3 biggest moves) │
└───────────────────────────────────────────────────────────────────────────────┘
```

### 3.3 What collapses or reorders on mobile

| Element | Desktop | Mobile |
|---|---|---|
| Hero | Two columns: number+interval left, stat rail right | One column; **order: record → number → interval → stat 2-up → seed ladder → next three → timestamp**. The number is never pushed below the fold. |
| Nav | Four inline anchor links | Collapses to a single "Jump to" `<details>` disclosure, or omit entirely — the page is short enough that in-page nav is optional. Do **not** build a hamburger drawer. |
| Rooting band | Single line: rank, teams, OVER, bar, number | Stacks to three rows: status line / team–OVER–team / axis+bar+number. Bar goes full band width. |
| Swing axis labels | Per-row | Rendered **once** above the first band, with `aria-hidden` repeats suppressed |
| Schedule + NFC | Side by side | Stacked, schedule first |
| Schedule table | 6 columns | 4 columns; drop opponent record and venue detail into the row's `<details>`. Never horizontal-scroll a table on a phone. |
| Seed ladder | 7 slots + bars + labels | Same 7 slots (they fit at 360px as 2-char cells), bars shortened |
| History chart | 100% width, 280px tall, annotated | 180px tall, annotations reduced to one |

**The hero at a glance on a phone is the single hardest constraint.** Guarantees: the probability number is `24vw` at the small end (86px at 360px wide), gold-bright at 11.60:1, with a one-line sentence-case label directly beneath it. Record, division odds, and seed are all subordinate in size. Nothing above the number except a 52px sticky header and the team name line. Measured against a 360×640 viewport, the number, its label, the interval bar, and the timestamp all sit above the fold.

---

## 4. The rooting-guide component in detail

This is the heart of the site and the place to spend the design budget.

### 4.1 Visual language

Each game is a `.band`. Reading order left to right is literally the sentence: **CAR — OVER — ATL**, with "root for" attached to the winner you want.

- Team identity = a **color slab** (a 10px-wide × full-cap-height block of the team's primary color with a 3px secondary-color stripe at its base — a helmet stripe) plus the **abbreviation in Big Shoulders 800 caps** plus the **nickname in `--fs-xs`**. No logos. See §6.
- **OVER** is set in `--fs-over`, letter-spaced `.18em`, in `--gold` with a 1px gold rule running left and right of it to the team blocks. It is the pivot of the row, visually and structurally (it is the center column of the grid).
- The team you root *for* gets: the gold "↑ root for" tag beneath it, `--ink-0` abbreviation, and full-opacity slab. The other team gets `--ink-3` abbreviation and a slab at 55% opacity. **Opacity difference is a third redundant cue, never the only one.**
- Rank numeral sits in the 3px leading edge gutter, Big Shoulders 700, `--ink-3`. Games with no leverage get an em dash instead of a rank.

### 4.2 Encoding swing magnitude — a diverging, fixed-domain, two-sided bar

Every game has two outcomes, one of which helps and one of which hurts. Showing only the helpful one overstates the case. So:

- **Axis is centered at zero** and shared across the whole week: domain is `±ceil(max(|swing|) across all games this week)`, rounded up to the next whole point, **minimum ±2**. Bars are therefore *comparable between rows* — a long bar means a lot, always. Per-row normalization is forbidden; it makes a 0.4-point game look identical to a 6-point game.
- The axis is drawn **once**, above the first band, with ticks at `−max, 0, +max`. Each band shows only the zero line as a 1px `--ink-3` vertical rule.
- **Primary bar**: the root-for outcome's gain, extending right from zero, filled from the `--swing-*` ramp by magnitude bucket.
- **Secondary bar**: the other outcome's cost, extending left from zero, filled `--against` `#8A9BA8`, rendered at 10px height versus the primary's 16px, and **revealed in the `<details>`** on mobile to keep the band glanceable — always visible on desktop where there is room.
- Encoding redundancy, so color is never load-bearing: **direction** (left vs. right of zero), **sign in the numeral** (`+3.1` / `−2.4`), **length**, **a diagonal hatch on the negative fill** (`repeating-linear-gradient`), and **the words** in the disclosure text.

### 4.3 Honesty about small and uncertain swings

Hard rules for the implementing agent. These are product requirements, not styling preferences.

| Bucket | Condition | Treatment |
|---|---|---|
| **No effect** | `|swing| < 0.3 pt` | `--neutral-fill` band, no rank, no OVER, no gold, no bar. Label: "Doesn't change Green Bay's odds." Teams joined by a lowercase "vs", not OVER. |
| **Negligible** | `0.3 ≤ |swing| < 0.8` | `--swing-1`. Numeral shown as `<1 point` — **not** `+0.4`. Label: "Barely moves the needle." |
| **Slight** | `0.8 ≤ |swing| < 2` | `--swing-2`. One decimal. "Small help." |
| **Meaningful** | `2 ≤ |swing| < 5` | `--swing-3`. One decimal. |
| **Big** | `5 ≤ |swing| < 10` | `--swing-4`. |
| **Huge** | `|swing| ≥ 10` | `--swing-5`. Band gets a gold top rule. |

Three more honesty constraints:

1. **Uncertainty gate.** If the inter-source spread on GB's own playoff probability is *larger than the swing being claimed*, do not print a precise swing. Render `too close to call` with a hollow, outlined bar at the estimated length and a tooltip explaining that the models disagree by more than this game is worth. This is the single most important rule in the section — it prevents the site from spending three significant figures of apparent precision on noise.
2. **Precision ceiling.** One decimal place, ever. Never `+3.14`. If the underlying model only produces integer odds, show integers.
3. **No "must win" language** unless the probability is exactly 0 or 100. Use "GB is eliminated from the 3 seed if…" only when the computed value is 0.

### 4.4 Game state: upcoming / live / final

Encoded on the leading edge, in a status pill, and in text — three channels, no reliance on color.

| State | Leading edge | Status pill | Band |
|---|---|---|---|
| **Upcoming** | 3px `--hairline-2` | none; kickoff in `--ink-3`, e.g. "Sunday 1:00 PM" | normal |
| **Live** | 3px `--live` `#FF6B5B` | `● Live · 2nd 7:41` — dot + the word "Live" + clock, `--live` text at 5.69:1 on surface | `--surface-2` background to lift it; live bands sort to the top of their leverage tier |
| **Final** | 3px `--ink-4` | `Final · CAR 24–17` with a ✓ or ✕ glyph indicating whether the result helped GB | band drops to 72% opacity, swing numeral changes tense: "gained +3.1" |

"Live" on a static hourly page is a real honesty problem: the in-game clock will be up to an hour stale. Therefore the live pill shows **the state as of the refresh timestamp**, worded that way — `● Live · 2nd 7:41 as of 1:07 PM` — and any band in the live state forces the staleness warning threshold down to **20 minutes** (§5).

### 4.5 Illustrative markup and CSS

```html
<ol class="guide" aria-describedby="swing-axis-note">
  <li class="band band--live" style="--team-a:#0085CA; --team-a-2:#101820; --team-b:#A71930; --team-b-2:#000000;">
    <article aria-labelledby="g-car-atl">
      <p class="band__status">
        <span class="pill pill--live"><span class="dot" aria-hidden="true"></span>Live</span>
        <span>2nd quarter 7:41, as of 1:07 PM</span>
      </p>
      <h3 class="band__matchup" id="g-car-atl">
        <span class="team team--for">
          <span class="team__slab" aria-hidden="true"></span>
          <abbr class="team__abbr" title="Carolina Panthers">CAR</abbr>
          <span class="team__name">Panthers</span>
          <span class="team__tag"><span aria-hidden="true">&uarr;</span> root for</span>
        </span>
        <span class="band__over">over</span>
        <span class="team team--against">
          <span class="team__slab" aria-hidden="true"></span>
          <abbr class="team__abbr" title="Atlanta Falcons">ATL</abbr>
          <span class="team__name">Falcons</span>
        </span>
      </h3>

      <!-- bar is decorative; the number and the <details> carry the meaning -->
      <div class="swing" aria-hidden="true" style="--pos:62%; --neg:48%;">
        <span class="swing__neg"></span><span class="swing__zero"></span><span class="swing__pos"></span>
      </div>
      <p class="swing__value"><strong>+3.1</strong> points if Carolina wins</p>

      <details class="band__more">
        <summary>What if Atlanta wins?</summary>
        <p>Green Bay's playoff odds fall <strong>2.4 points</strong>, to 84.6%.</p>
      </details>
    </article>
  </li>
</ol>
```

```css
.band {
  background: var(--surface);
  border-radius: var(--r-1);
  box-shadow: inset 3px 0 0 var(--hairline-2);
  padding: var(--s-4) var(--s-4) var(--s-4) var(--s-5);
}
.band--live    { background: var(--surface-2); box-shadow: inset 3px 0 0 var(--live); }
.band--final   { opacity: .72; box-shadow: inset 3px 0 0 var(--ink-4); }
.band--no-move { background: var(--neutral-fill); box-shadow: inset 3px 0 0 var(--hairline); }

.band__matchup {
  display: grid; gap: var(--s-2);
  grid-template-columns: 1fr auto 1fr;
  align-items: center;
  font-family: var(--font-display);
}
.team__abbr      { font-size: var(--fs-team); font-weight: 800; letter-spacing:.02em;
                   text-decoration: none; color: var(--ink-0); }
.team--against .team__abbr { color: var(--ink-3); }
.team--against .team__slab { opacity: .55; }
.team__slab      { display:block; width:10px; height:1.6em;
                   background: linear-gradient(var(--team-a) 0 82%, var(--team-a-2) 82% 100%); }
.team--against .team__slab { background: linear-gradient(var(--team-b) 0 82%, var(--team-b-2) 82% 100%); }
.team__tag       { font-family: var(--font-text); font-size: var(--fs-xs);
                   font-weight: 600; color: var(--gold); }
.band__over      { font-size: var(--fs-over); font-weight: 700; letter-spacing:.18em;
                   text-transform: uppercase; color: var(--gold); }

/* diverging bar: zero is the exact centre of the track */
.swing { position: relative; height: 16px; margin-top: var(--s-3);
         background: var(--bar-track); border-radius: var(--r-1);
         display: grid; grid-template-columns: 1fr 1fr; }
.swing__zero { position:absolute; left:50%; top:-2px; bottom:-2px;
               width:1px; background: var(--ink-3); }
.swing__pos  { grid-column:2; width: var(--pos); height:100%; background: var(--swing-fill); }
.swing__neg  { grid-column:1; justify-self:end; width: var(--neg); height:10px;
               align-self:center; background: var(--against);
               background-image: repeating-linear-gradient(45deg,
                 rgb(0 0 0 / .28) 0 3px, transparent 3px 6px); }
.swing__value { font-family: var(--font-display); font-size: var(--fs-stat);
                font-variant-numeric: tabular-nums; color: var(--gold); }

/* bars grow from zero on first paint only */
@media (prefers-reduced-motion: no-preference) {
  .swing__pos, .swing__neg { transition: width .5s cubic-bezier(.2,.7,.3,1); }
}
```

---

## 5. Probability display: ethics and clarity

### 5.1 Consensus plus range

**Never show a bare consensus number.** The hero's device is the interval:

```
   87%
   chance to make the playoffs

   84 ├──────────────●───────────┤ 91
   consensus of 5 models · 7 point spread
   ⌄ see each source
```

Rules:

- The interval bar is **drawn to scale on a 0–100 domain** (so a 7-point spread looks like 7 points of a hundred, not like a full-width bar). The consensus dot is positioned at the consensus value, not at the midpoint of the range — they differ when sources are skewed, and that asymmetry is information.
- **Method stated in words, not just implied**: "median of 5 public models". If sources are weighted, say so and say how.
- `<details>` lists every source with its own number and its own timestamp. Each source named and linked. This is both honest and the thing that makes the site trustworthy to a friend the owner shares it with.
- **Integer precision for probabilities.** `87%`, never `87.3%`. Public playoff models do not agree to a tenth of a point; printing one invents precision. Swings get one decimal only because they are *differences* within a single model, where the extra digit is meaningful.
- **Clinched / eliminated are not probabilities.** At exactly 100 or 0, replace the number with a `✓ Clinched` or `✕ Eliminated` chip and the words. Never print "100%" for a mathematically clinched outcome or "0%" for an eliminated one.
- **Spread warning.** If the spread across sources exceeds 15 points, the hero adds a line in `--warn`: "Models disagree sharply this week." That is the reader's cue to discount everything below.
- **Forbidden presentations**: a speedometer/gauge, a single number with a glow and no interval, a number animating continuously, a trend arrow without a stated comparison period, and any phrasing like "experts say" or "projected to".
- Seed probabilities are a **distribution, not a ranking** — render all seven as small bars that visibly sum to the playoff probability, with "miss the playoffs" as the eighth bar. This prevents the common error of reading "3 seed: 22%" as a prediction.

### 5.2 The "last refreshed" display

Server-renders complete and correct; JS enhances.

```html
<p class="refreshed">
  Updated
  <time id="refreshed" datetime="2026-12-04T18:07:00Z"
        data-refreshed-utc="2026-12-04T18:07:00Z">Dec 4, 2026 at 6:07 PM UTC</time>
</p>
<p id="stale" class="stale" hidden role="status"></p>
```

```js
const el = document.getElementById('refreshed');
const iso = el.dataset.refreshedUtc;
const then = new Date(iso);
const mins = Math.round((Date.now() - then) / 60000);

// absolute local time, always available as the accessible name + native tooltip
const abs = then.toLocaleString(undefined, {
  weekday:'short', month:'short', day:'numeric',
  hour:'numeric', minute:'2-digit', timeZoneName:'short'
});
el.title = abs;
el.setAttribute('aria-label', `Updated ${abs}`);

// relative text via Intl, no library
const rtf = new Intl.RelativeTimeFormat(undefined, { numeric:'auto' });
el.textContent = mins < 1 ? 'just now'
  : mins < 60 ? rtf.format(-mins, 'minute')
  : mins < 1440 ? rtf.format(-Math.round(mins/60), 'hour')
  : rtf.format(-Math.round(mins/1440), 'day');

// staleness: tighter threshold while any game is live
const live = document.querySelector('.band--live') !== null;
const warnAt = live ? 20 : 90;
const staleAt = 360;
const box = document.getElementById('stale');
if (mins >= staleAt) {
  box.hidden = false; box.className = 'stale stale--hard';
  box.textContent = `This data is ${Math.round(mins/60)} hours old. The hourly update has not run. Treat every number here as out of date.`;
} else if (mins >= warnAt) {
  box.hidden = false; box.className = 'stale stale--soft';
  box.textContent = live
    ? `Games are in progress and this data is ${mins} minutes old. Scores and odds have likely moved.`
    : `This data is ${mins} minutes old; it normally refreshes hourly.`;
}
el.closest('.refreshed').dataset.stale = mins >= staleAt ? 'hard' : mins >= warnAt ? 'soft' : 'ok';
```

Thresholds and rationale:

| Age | State | Treatment |
|---|---|---|
| < 90 min (< 20 min if a game is live) | fresh | plain `--ink-3` text |
| ≥ 90 min / ≥ 20 min live | **soft warning** | `#FFD166` on `#3A2A08` (9.62:1) inline banner beneath the hero, `role="status"` |
| ≥ 6 hours | **hard warning** | Full-width banner above the hero: `--warn` `#FFD166` fill, `#0B1A14` text (**12.43:1**), `⚠` glyph, and the hero probability number drops to `--ink-2` instead of gold so it stops reading as live truth |

90 minutes allows exactly one missed hourly run before complaining. The staleness banner carries **no animation** — it must be instantly readable, and motion on a warning delays comprehension.

Locale handling: `toLocaleString(undefined, …)` and `RelativeTimeFormat(undefined, …)` use the visitor's own locale and zone. The server never guesses a timezone; it emits UTC and lets the client localize. The server-rendered fallback is explicitly labeled "UTC" so it is never ambiguous when JS is off.

---

## 6. Logos, images, and intellectual property

**Be straight with the owner about this. Short version: the design should not need logos, and it will look better without them.**

### 6.1 What the rights actually are

- **Team names, nicknames, and wordmarks** ("Packers", "Panthers") are trademarks of the clubs and/or NFL Properties. Using a team's name *to refer to that team* is nominative use and is the ordinary, low-risk way anyone writes about sports. Trademark law's concern is consumer confusion about **source, affiliation, or endorsement** — not the mere mention of a name.
- **Team logos and helmet marks** are both trademarked *and* protected by copyright as graphic works. Reproducing them is a copyright question on top of a trademark question, and "I found it on a CDN" is not a license.
- **Player and game photography** is licensed editorial content, typically Getty Images or AP, often with additional NFL/NFLPA rights layered on. This is the highest-risk category by a wide margin. Stock agencies run automated reverse-image enforcement and send settlement demands for single unlicensed images; that is a routine, documented part of their business, and a GitHub Pages site is trivially crawlable.
- Note also that most logo-API services and sports-data CDNs have terms of service that prohibit exactly this use, so hotlinking can breach a contract even where the IP analysis is murky.

### 6.2 What is normal practice

Thousands of non-commercial fan blogs use team logos and are never contacted. The realistic worst case for a personal, ad-free fan page is not a lawsuit — it is a **DMCA notice to GitHub**, which GitHub acts on, and which can disable the Pages site or the repository. For photography, the realistic worst case is a **settlement demand letter with a four-figure number**. Neither is likely for a small personal site; neither is worth risking for decoration the design does not need.

Three factors meaningfully reduce risk and should be locked in regardless of which option is chosen: **no advertising, no merchandise, no monetization of any kind**; a **prominent disclaimer**; and **no use of the NFL shield or any team's name in the site's own title, logo, domain, or branding** in a way that could read as official.

### 6.3 Options, ranked from lowest to highest risk

| # | Option | Risk | Notes |
|---|---|---|---|
| **1** | **No logos, no photos.** Team identity from official color pairs + abbreviations + names as text. | **Lowest.** Text references are nominative use; a team's colors used to identify that team on a fan page are not a credible trade-dress claim absent commercial use. | **Recommended default.** Nothing to take down. |
| 2 | Hotlink logos from a public sports CDN (ESPN, etc.) | Low–moderate | You don't host the file, so a DMCA against you has less to bite on — but you are still displaying unlicensed marks, you are almost certainly breaching that CDN's ToS, the URLs break without warning mid-season, it adds a third-party request that undercuts the performance budget, and it leaks your visitors' IPs and referrer to a third party. Fragile *and* unlicensed is the worst combination. |
| 3 | Bundle logo files in the repo | Moderate | Now *you* are the one hosting and distributing the copyrighted work. This is the version most likely to draw a DMCA notice against the repo, with the Pages site as collateral. |
| 4 | Redraw logos yourself "in your own style" | Moderate–high | Derivative works of the copyrighted graphics, and still the trademarks. Feels safer than it is. |
| 5 | Player/game photography from Getty, AP, or image search | **Highest.** Do not do this. | Active, automated, commercially motivated enforcement with real monetary demands. There is no version of this site that needs a player photo. |

### 6.4 The recommended design — broadcast graphics with zero copyrighted assets

The whole point: **color, type, and layout are what make a broadcast graphic read as a broadcast graphic.** Logos are the least of it. The chyron is the band, the hard edge, the condensed caps, the gold pivot, the ranked stack.

Each team is rendered as a `.team-chip` from three data fields — no images anywhere:

```json
{ "abbr": "CAR", "city": "Carolina", "nickname": "Panthers",
  "primary": "#0085CA", "secondary": "#101820",
  "mark_text_on_primary": "#0B1A14" }
```

```html
<span class="team-chip" style="--tp:#0085CA; --ts:#101820; --tc:#0B1A14;">
  <abbr title="Carolina Panthers">CAR</abbr>
</span>
```

```css
.team-chip {
  display: inline-grid; place-items: center;
  min-width: 3.25ch; padding: .18em .4em;
  background: var(--tp);
  border-bottom: 3px solid var(--ts);     /* the helmet stripe */
  border-radius: var(--r-1);
  font-family: var(--font-display); font-weight: 800; letter-spacing: .03em;
  color: var(--tc);
}
.team-chip abbr { text-decoration: none; }
```

**Critical implementation detail, measured.** Text contrast on team colors varies enormously, so the chip's text color must be **computed at build time**, not hardcoded to white. Taking the better of `#FFFFFF` and `#0B1A14`:

| Team color | white | dark `#0B1A14` | use |
|---|---|---|---|
| CHI `#0B162A` | **18.07:1** | 1.01:1 | white |
| DAL `#041E42` | **16.54:1** | 1.08:1 | white |
| SEA `#002244` | **16.00:1** | 1.12:1 | white |
| NYG `#0B2265` | **14.68:1** | 1.22:1 | white |
| WAS `#5A1414` | **13.59:1** | 1.32:1 | white |
| GB `#203731` | **12.71:1** | 1.41:1 | white |
| MIN `#4F2683` | **10.84:1** | 1.65:1 | white |
| LAR `#003594` | **10.84:1** | 1.65:1 | white |
| PHI `#004C54` | **9.71:1** | 1.84:1 | white |
| ARI `#97233F` | **7.99:1** | 2.24:1 | white |
| SF `#AA0000` | **7.75:1** | 2.31:1 | white |
| ATL `#A71930` | **7.43:1** | 2.41:1 | white |
| TB `#D50A0A` | **5.42:1** | 3.31:1 | white |
| DET `#0076B6` | **4.92:1** | 3.64:1 | white |
| **CAR `#0085CA`** | 4.03:1 ✗ | **4.44:1** | **dark** — white *fails AA here* |
| **NO `#D3BC8D`** | 1.85:1 ✗ | **9.68:1** | **dark** |

Build-time rule, in the renderer:

```python
def chip_text(bg):
    w, d = ratio("#FFFFFF", bg), ratio("#0B1A14", bg)
    best = "#FFFFFF" if w >= d else "#0B1A14"
    if max(w, d) >= 4.5:
        return ("fill", best)
    return ("outline", None)   # fall back: team colour becomes a 4px edge rule,
                               # abbreviation set in --ink-1 on --surface
```

The outline fallback keeps the system honest: if no text color reaches 4.5:1 on a team's color (Carolina is the borderline case at 4.44:1, and a few secondary colors fail outright), the chip renders as an outlined block with the team color as a 4px leading rule and the abbreviation in `--ink-1` on `--surface` (14.70:1). Accessibility never loses to brand fidelity. Because chip text is ≥24px Big Shoulders in the bands, it technically qualifies as large text (3:1), but hold the 4.5:1 bar anyway — the same chips appear at `--fs-sm` in the schedule and NFC tables.

**A logo adapter, for later.** Isolate everything team-identity into one template macro, `team_chip(team, size)`, and one optional JSON field, `logo`. If the owner later decides to accept the risk, adding logos is a change to one macro — not a redesign. Write the macro now, leave `logo` unset. Document this in the handoff so the decision stays reversible and cheap.

### 6.5 Disclaimer — required, exact placement

Footer on every page, in `--ink-2` at `--fs-sm` (10.53:1 — legible, not buried in 10px grey):

> This is an independent fan project. It is not affiliated with, authorized, endorsed by, or in any way officially connected with the National Football League, the Green Bay Packers, or any NFL club. Team names and abbreviations are used only to identify the teams. All trademarks are the property of their respective owners. Playoff odds are aggregated from the public sources listed above; they are estimates, not predictions, and may be wrong or out of date.

Also: the same first two sentences in the repo `README.md`, and `<meta name="description">` beginning "Unofficial fan-made…". Site title should avoid implying officiality — something like **"Scoreboard Watching — an unofficial Green Bay rooting guide"** rather than anything shaped like "NFL Playoff Central".

---

## 7. Accessibility and performance

### 7.1 Semantics

- `<header>` / `<main>` / `<section aria-labelledby>` / `<footer>`. One `<h1>` (the team + record line in the hero), `<h2>` per section, `<h3>` per rooting band.
- Rooting guide is an **`<ol>`** — it is ranked, and that ranking is content. Schedule and NFC picture are real `<table>`s with `<caption>`, `<thead>`, `<th scope="col">`, and `<th scope="row">` on the team cell.
- `<abbr title="Carolina Panthers">CAR</abbr>` so abbreviations are expandable; `text-decoration: none` to kill the dotted underline.
- Expandable detail uses native **`<details>`/`<summary>`** — free keyboard support, free screen-reader semantics, zero JS. Do not hand-roll a disclosure.
- `<time datetime>` for every date and timestamp.
- Decorative bars get `aria-hidden="true"`; the meaning lives in adjacent real text. Do **not** put a long `aria-label` on a bar and call it done — sighted keyboard users and translation tools don't get it.
- Skip link to `#main` as the first focusable element.
- `role="status"` on the staleness banner so it is announced if JS adds it after load. `aria-live` is otherwise unused — the page is static.

### 7.2 Keyboard and pointer

- Logical DOM order equals visual order at every breakpoint. No `order` or `grid-area` reordering that desynchronizes tab order from reading order — mobile reordering is done by changing the grid flow of a container whose children are already in the correct source order.
- `:focus-visible` dual ring (§2.1), never `outline: none`.
- All interactive targets ≥44×44 CSS px, including `<summary>` (give it `padding: var(--s-3) 0; min-height: 44px`).
- Tooltips are native `title` plus a visible `<details>` alternative — hover-only information is never the only path.

### 7.3 Color-blind-safe encoding — the rule

**Nothing on this page means anything by color alone.** Checklist the agent must satisfy:

| Meaning | Color | Redundant cue 1 | Redundant cue 2 |
|---|---|---|---|
| Root for this team | gold | the word "root for" | ↑ glyph + bold weight + full-opacity slab |
| Root against | ink-3 / steel | position (right of OVER) | 55%-opacity slab |
| Positive swing | gold ramp | bar extends **right** of zero | `+` sign in the numeral |
| Negative swing | steel `#8A9BA8` | bar extends **left** of zero | `−` sign + **diagonal hatch fill** |
| Win | `--win` | literal **W** | result score text |
| Loss | `--loss` | literal **L** | result score text |
| Live | `--live` | the word **"Live"** | dot glyph + raised surface |
| Doesn't matter | `--neutral-fill` | the sentence "Doesn't change Green Bay's odds" | no rank numeral, no bar |
| GB's row in NFC table | gold edge | the text "← you" | `<th>` bold + `aria-current="true"` |
| Above/below cut line | — | a **labeled dashed rule** reading "playoff cut line" | seeds numbered 1–7, others dashed |

The gold/steel diverging pair was chosen to separate on the blue–yellow axis specifically so it survives red–green CVD; verify with a deuteranopia and a protanopia simulation before shipping.

### 7.4 Motion preference

```css
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: .01ms !important; animation-iteration-count: 1 !important;
    transition-duration: .01ms !important; scroll-behavior: auto !important;
  }
}
```
The hero count-up is additionally gated in JS (`matchMedia('(prefers-reduced-motion: reduce)').matches` → write the final value immediately), because a count-up implemented in JS will otherwise ignore the CSS escape hatch.

### 7.5 Performance

**Targets: Lighthouse 100 / 100 / 100 / 100.** Realistic and achievable for a static document with no third-party requests. Treat anything below 100 on Performance or Accessibility as a bug.

Core Web Vitals: **LCP < 1.0s** on simulated 4G (the LCP element is the hero number — text in the initial HTML, with its font preloaded), **CLS = 0** (no client-rendered content, `size-adjust` fallback metrics, fixed-width tabular numerals, explicit SVG `viewBox` + `aspect-ratio`), **INP < 50ms** (no long tasks; the only handlers are `<details>` toggles).

**Page weight budget (gzipped, total ≤ 120KB):**

| Asset | Budget |
|---|---|
| `index.html` (data inlined + inline SVG chart) | ≤ 35KB |
| `app.css` | ≤ 12KB |
| `app.js` | ≤ 4KB |
| Fonts: 2 × woff2, latin subset | ≤ 60KB |
| Images | **0KB** |
| Third-party requests | **0** |
| **Total** | **≤ 111KB, ~8 requests** |

**Font loading strategy:**

```html
<link rel="preload" href="/static/fonts/big-shoulders-display-latin-800.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/static/fonts/ibm-plex-sans-latin-400.woff2" as="font" type="font/woff2" crossorigin>
```

```css
@font-face {
  font-family: 'Big Shoulders Display'; src: url('../fonts/big-shoulders-display-latin-800.woff2') format('woff2');
  font-weight: 800; font-display: swap; unicode-range: U+0000-00FF,U+2013-2014,U+2018-201A,U+2192,U+2193;
}
/* metric-matched fallback so the swap causes no layout shift */
@font-face {
  font-family: 'BSD Fallback'; src: local('Arial Narrow'), local('Helvetica Neue Condensed');
  size-adjust: 92%; ascent-override: 90%; descent-override: 22%; line-gap-override: 0%;
}
```

Ship **four font files maximum**: Big Shoulders 700 and 800, Plex Sans 400 and 600. Subset to Latin plus the handful of punctuation and arrow glyphs actually used (`pyftsubset --unicodes=...`). Do not ship variable-font full ranges; do not ship italics (the design uses none). Inline the CSS if it lands under 10KB and skip the stylesheet request entirely — at this size that is a genuine win. `app.js` as `<script type="module">` at the end of `<body>` (module scripts are deferred by default).

GitHub Pages serves gzip/brotli and sets caching headers automatically; version `app.css`/`app.js` with a content hash in the filename so hourly HTML commits don't bust the asset cache.

---

## 8. Animation and motion

A single orchestrated moment on load, and motion that answers a tap. Nothing else. Scattered scroll-reveals and hover-lifts on every band are the generic default and would cheapen the whole thing.

**Where motion is specified:**

| Where | Spec | Why it earns its place |
|---|---|---|
| Hero probability count-up | 0 → value, **600ms**, `cubic-bezier(.2,.7,.3,1)`, **first load only**, `tabular-nums` in a fixed-width container so nothing reflows | Draws the eye to the one number the site exists to show. The single orchestrated moment. |
| Hero interval-bar draw | Width 0 → final, 500ms, **120ms after** the count-up starts | Ties the interval to the number as one gesture, reinforcing that they are a single fact |
| Swing-bar fills | Width 0 → final, 500ms, **staggered 40ms per row, capped at 6 rows**, then instant | Lets the eye compare lengths as they resolve; the cap keeps the fold from feeling slow |
| Live dot pulse | `opacity 1 → .35`, 1.6s, `ease-in-out`, infinite | The only ambient motion on the page; it marks the only genuinely changing thing |
| `<details>` expand | `height` via `interpolate-size: allow-keywords` / `grid-template-rows` 180ms ease-out | Answers the user's tap and shows what changed |
| Focus ring | No transition — appears instantly | A delayed focus ring is a usability bug |

**Where motion is forbidden — list this explicitly in the handoff:**

- No scroll-triggered reveals or fade-and-slide-up on sections. Every one of them.
- No hover lift, scale, or shadow transition on bands or table rows. Hover may change background by one step, instantly.
- No parallax, no animated gradients, no shimmer, no animated background texture.
- No count-up on any number other than the hero's. Count-ups on twenty numbers at once read as a slot machine and make the data feel fake.
- **No motion of any kind on the staleness warning**, including fade-in. It must be readable the instant it exists.
- No carousel, no auto-advance, no marquee ticker — the "scores ticker" instinct is wrong here because the data is hourly, not live.
- No skeleton loaders or spinners anywhere. There is nothing to load.

```css
@media (prefers-reduced-motion: no-preference) {
  .pill--live .dot { animation: pulse 1.6s ease-in-out infinite; }
}
@keyframes pulse { 50% { opacity: .35; } }
```

---

## 9. Component inventory

| # | Component | Notes |
|---|---|---|
| 1 | `SiteHeader` | Sticky, 52px, 2px gold top rule, site name + optional jump links |
| 2 | `SkipLink` | First focusable element |
| 3 | `HeroProbability` | `--fs-hero` number + sentence-case label + count-up |
| 4 | `IntervalBar` | 0–100 domain, range endpoints, consensus dot, source `<details>` |
| 5 | `StatPair` | 2-up grid: division-win %, current seed |
| 6 | `SeedLadder` | 7 slots + "out", current seed marked, per-seed probability bars summing to the playoff probability |
| 7 | `NextThree` | Three rows: date, opponent (with venue prefix at/vs), win probability |
| 8 | `RefreshedTime` | `<time>` + relative text + local tooltip |
| 9 | `StalenessBanner` | Soft and hard variants, `role="status"` |
| 10 | `SectionHead` | Display-2 headline + optional count/summary line |
| 11 | `RootingBand` | The core component. Variants: `--upcoming`, `--live`, `--final`, `--no-move` |
| 12 | `TeamChip` | Color slab + abbreviation + nickname; build-time text-contrast resolution; outline fallback |
| 13 | `SwingBar` | Diverging, fixed shared domain, hatched negative, 6 magnitude buckets, `too close to call` state |
| 14 | `SwingAxis` | Rendered once above the first band |
| 15 | `StatusPill` | `live` / `final` / `clinched` / `eliminated` variants; glyph + word + color |
| 16 | `BandDetails` | Native `<details>`: the opposite outcome, signed |
| 17 | `ScheduleTable` | Full season; W/L glyph + color; upcoming rows show win probability |
| 18 | `PlayoffPictureTable` | Seeds 1–7, labeled dashed cut line, "in the hunt" rows, GB highlighted with `aria-current` |
| 19 | `OddsHistoryChart` | Server-rendered inline SVG polyline, sparse axis, 2–3 annotations |
| 20 | `SourceList` | Inside `<details>`: each source, its number, its timestamp, its link |
| 21 | `Disclaimer` | Footer, `--ink-2`, `--fs-sm` |

---

## 10. Design tokens — the CSS custom-property block

Drop this at the top of `app.css` verbatim.

```css
:root {
  /* ---- surfaces ---- */
  --bg:            #0B1A14;  /* page */
  --surface:       #11261D;  /* bands, cards */
  --surface-2:     #173226;  /* raised / expanded / table head */
  --green-mid:     #203731;  /* official Packers green */
  --bar-track:     #20402F;  /* bar troughs — 1.39:1 on surface, intentional */
  --neutral-fill:  #2B3A33;  /* "doesn't matter" bands */

  /* ---- ink (ratios: bg / surface / surface-2) ---- */
  --ink-0:         #FFFFFF;  /* 17.92 / 15.92 / 13.81 */
  --ink-1:         #F2F7F4;  /* 16.54 / 14.70 / 12.75 */
  --ink-2:         #C6D6CC;  /* 11.85 / 10.53 /  9.14  <- body default */
  --ink-3:         #9BB0A4;  /*  7.80 /  6.93 /  6.01 */
  --ink-4:         #7E948A;  /*  5.54 /  4.92 /  4.27  <- never on surface-2 */
  --ink-on-gold:   #0B1A14;  /* 10.20 on --gold */

  /* ---- gold ---- */
  --gold:          #FFB612;  /* 10.20 /  9.06 /  7.86 */
  --gold-bright:   #FFC845;  /* 11.60 / 10.31 /  8.94 */
  --gold-dim:      #C98A0A;  /*  6.08 /  5.40 /  4.68  <- never on --green-mid */

  /* ---- semantic ---- */
  --win:           #5FD39A;  /*  9.62 /  8.55 /  7.41 */
  --loss:          #F2808C;  /*  7.03 /  6.25 /  5.42 */
  --live:          #FF6B5B;  /*  6.40 /  5.69 /  4.94 */
  --warn:          #FFD166;  /* 12.43 / 11.04 /  9.58 */
  --warn-bg:       #3A2A08;  /* --warn on it: 9.62 */
  --against:       #8A9BA8;  /* negative bar fill  6.26 / 5.56 / 4.82 */
  --against-text:  #9FB3C2;  /* negative text      8.28 / 7.36 / 6.38 */

  /* ---- swing magnitude ramp (non-text, all >=3:1 vs surface) ---- */
  --swing-1:       #6E8F7E;  /* negligible  4.47 on surface */
  --swing-2:       #9C9A4E;  /* slight      5.42 */
  --swing-3:       #C9A21A;  /* meaningful  6.57 */
  --swing-4:       #FFB612;  /* big         9.06 */
  --swing-5:       #FFD166;  /* huge       11.04 */

  /* ---- lines ---- */
  --border-strong: #4C7A5E;  /* 3.63 on bg / 3.22 on surface — meets 1.4.11 */
  --hairline:      #2A4A3A;  /* decorative only */
  --hairline-2:    #355C46;  /* table row rules */
  --focus:         #FFC845;

  /* ---- type ---- */
  --font-display: 'Big Shoulders Display','BSD Fallback','Arial Narrow',system-ui,sans-serif;
  --font-text:    'IBM Plex Sans',system-ui,-apple-system,'Segoe UI',sans-serif;

  --fs-hero:      clamp(4.5rem, 24vw, 8.5rem);
  --fs-display-1: clamp(2rem, 7vw, 3.25rem);
  --fs-display-2: clamp(1.5rem, 5vw, 2rem);
  --fs-team:      clamp(1.75rem, 8vw, 2.5rem);
  --fs-over:      clamp(.875rem, 3.5vw, 1.125rem);
  --fs-stat:      clamp(1.75rem, 6vw, 2.5rem);
  --fs-lg:        1.125rem;
  --fs-base:      1rem;
  --fs-sm:        .875rem;
  --fs-xs:        .75rem;

  --lh-display:   .88;
  --lh-body:      1.55;
  --ls-over:      .18em;
  --measure:      68ch;

  /* ---- space ---- */
  --s-1: 4px;  --s-2: 8px;  --s-3: 12px; --s-4: 16px; --s-5: 24px;
  --s-6: 32px; --s-7: 48px; --s-8: 64px; --s-9: 96px;

  /* ---- radii (deliberately near-zero) ---- */
  --r-0: 0; --r-1: 2px; --r-pill: 999px;

  /* ---- elevation (no soft grey shadows) ---- */
  --edge-inset:   inset 3px 0 0;
  --sheen:        inset 0 1px 0 rgb(255 255 255 / .04);
  --header-shade: 0 1px 0 var(--hairline), 0 8px 24px rgb(0 0 0 / .45);

  /* ---- motion ---- */
  --ease-out:  cubic-bezier(.2,.7,.3,1);
  --dur-fast:  180ms;
  --dur-mid:   500ms;
  --dur-slow:  600ms;

  /* ---- layout ---- */
  --container:  56rem;
  --bp-wide:    600px;
  --bp-split:   900px;
  --bp-max:    1280px;

  color-scheme: dark;
}

@media (prefers-contrast: more) {
  :root { --ink-2: #F2F7F4; --ink-3: #C6D6CC;
          --hairline: #4C7A5E; --hairline-2: #4C7A5E; }
}
```

---

## 11. Implementation checklist for Codex

1. Scaffold `templates/index.html.j2` with the section order from §3.1 and the component inventory from §9. **Semantics first**, styling second.
2. Paste the token block (§10) at the top of `app.css`. Do not introduce new colors, sizes, radii, or spacing values; if something seems missing, use the nearest token.
3. Build `team_chip()` as a macro with the build-time contrast resolution in §6.4, including the outline fallback. No image assets anywhere in the repo.
4. Build `RootingBand` + `SwingBar` with the **fixed shared axis domain** and the six magnitude buckets, including the `too close to call` uncertainty gate (§4.3). Compute the domain once per render across all of the week's games.
5. Render the timestamp as a complete absolute UTC string in the template; `app.js` only rewrites it.
6. Implement exactly the seven motion cases in §8 and nothing else.
7. Add the footer disclaimer verbatim (§6.5), plus the README and meta-description lines.
8. Verify before shipping: Lighthouse 100/100/100/100; keyboard-only pass through every `<details>` and link; deuteranopia and protanopia simulation of the rooting guide; render with CSS disabled (should read as a sensible document) and with JS disabled (should be fully usable); 360×640 viewport check that the hero number, label, interval, and timestamp are all above the fold.

---

## Key findings worth surfacing to the owner

- **The architecture choice is the whole answer to "no flash of empty content":** render the data into the HTML in the same hourly Action rather than fetching it on the client. This also removes the only real reason to use a framework.
- **The design is better without logos, not merely safer.** Color slabs, condensed caps, and the gold OVER pivot are what make it read as broadcast. Photography is the one category with active commercial enforcement and it buys nothing here. A one-macro logo adapter keeps the decision reversible.
- **White text fails AA on Carolina's blue (`#0085CA`, 4.03:1)** and on New Orleans' gold (`#D3BC8D`, 1.85:1). Chip text color must be computed per team at build time, with an outline fallback — hardcoding white is a real accessibility bug, not a hypothetical one.
- **The honesty rules in §4.3 and §5.1 are product requirements.** The uncertainty gate (suppress a precise swing when the inter-source spread exceeds the swing itself) and the integer ceiling on probabilities are what keep the site from manufacturing precision. Worth defending if they come under pressure to look slicker.
- **A static hourly page showing "live" games is a built-in honesty trap.** Live state must be worded "as of <time>" and must tighten the staleness threshold to 20 minutes.
- No facts from the user's memory store were needed or used for this section; nothing new about the user came up that is worth saving.
