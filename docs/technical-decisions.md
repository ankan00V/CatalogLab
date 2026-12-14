# Technical decisions — CatalogLab

A longer companion to the main README. Written after the project shipped,
so it reflects what survived contact with reality, not what I planned at
the start.

---

## Why skip native Power BI visuals entirely

The intent wasn't dogma. It was a constraint to force creativity. Power BI
gives you ~30 native visuals out of the box, and they cover 80% of business
needs perfectly well. The reason for the constraint:

- A portfolio that uses native visuals tells a recruiter "I configure
  charts." Useful, but undifferentiated.
- A portfolio that *doesn't* use native visuals forces you to confront
  Power BI as a rendering platform, not a chart picker. You learn the
  HTML Content visual, Deneb, DAX-as-templating-engine. That's a different
  skill set.
- The constraint compresses scope. Instead of debating "should this be a
  bar chart or a column chart," you ask "what is the cheapest custom thing
  that tells this story?" That question yields better visuals.

---

## DAX-generated HTML for KPI cards and the editorial header

### How it works

The HTML Content custom visual (Daniel Marsh-Patrick) accepts a single
field or measure as input. If that input returns an HTML string, the
visual renders it as an inline document. So a DAX measure that builds an
HTML string with `&` concatenation and `FORMAT(…)` calls becomes a tiny
template engine.

```dax
"<div class='kpi-number'>" & FORMAT([Total Titles], "#,##0", "en-US") & "</div>"
```

### When this approach wins

- **Number-formatting locale.** Power BI's regional settings inherit the
  model culture, where a pt-BR model returns `8.807` instead of `8,807`.
  Forcing the locale through the third argument of `FORMAT` is the
  cleanest fix. Readers often mistake that dot for a decimal separator.
- **Information density.** A native KPI card shows one number. The DAX
  card shows the headline number, a label, an icon, and a "top 3" sub-list
  inside the same tile.
- **Visual identity.** Editorial typography (light-weight, tabular nums,
  letter-spaced uppercase labels) is impossible to apply consistently
  across native visuals because each visual has its own formatting pane.
  In DAX-generated HTML, all the typography is one CSS block reused across
  all four cards.

### When it doesn't

- If the user needs to interact with the card (cross-filter from a click
  on the donut, drill through a country). HTML inside the visual is a
  rendered output; clicks on it don't propagate back into the Power BI
  filter context. Native visuals do.
- If the data is genuinely changing under filters and the layout has to
  reflow significantly. A DAX HTML string is rebuilt on every filter
  change; for large strings (~70KB+) you can hit DAX truncation limits.

### The 32K truncation gotcha

`MAX()` on a string column truncates at 32,766 characters. `MAX()` was
the first loader for the Sankey SVG measure; a 76 KB version produced a
silently broken visual. `SELECTEDVALUE()` returns the full string. This
is documented inline in `dax/sankey-html.dax`.

---

## Deneb for the beeswarm

The beeswarm is the only Deneb spec in the report (the heatmap was cut
during scope reduction). It uses Vega's `force` transform to pack ~8,700
title dots into three audience bands without overlap.

```json
"transform": [
  {"type": "filter", "expr": "datum.release_year >= 1945"},
  {"type": "formula", "as": "xf", "expr": "scale('x', datum.release_year)"},
  {"type": "formula", "as": "yf", "expr": "scale('y', datum.audience) + bandwidth('y') / 2"},
  {
    "type": "force",
    "iterations": 90,
    "static": true,
    "forces": [
      {"force": "x", "x": "xf", "strength": 0.9},
      {"force": "y", "y": "yf", "strength": 0.35},
      {"force": "collide", "radius": 2.6, "strength": 0.9}
    ]
  }
]
```

Two non-obvious things here:

- **`xf` / `yf` are pre-computed in formula transforms** rather than the
  mark encoding. The force transform only sees data, not mark properties.
  Putting `xf` on the mark's `enter` block made the chart render as a
  dotted line, because force never found a target.
- **`static: true`** runs the simulation once at load time and freezes
  it. With 8.7K points and a Power BI tenant that doesn't love long-
  running JS, the alternative (continuous animation) was unpleasant.

---

## The Sankey: pre-rendered SVG via Python, served by HTML Content

The Sankey is not a Deneb specification. It is a fully pre-rendered SVG.

### The chain

1. `python/03-build-aggregations.py` reads the cleaned title-country and
   title-genre bridges, computes top-15 source countries and top-10
   macro-genres, and aggregates the flow weights between them.
2. The same script's `render_sankey_svg_html` function lays out the
   nodes (source column on the left, target column on the right, heights
   proportional to total flow), routes the links as cubic Béziers between
   them, and emits a complete HTML document.
3. The output file `html/country-genre-sankey.html` is then loaded into
   the Power BI model as a one-row utility table via Power Query's
   `Text.FromBinary(File.Contents(…))`.
4. A measure (`Sankey HTML = SELECTEDVALUE(sankey_html_table[html])`)
   exposes the string to the HTML Content visual.

### Why pre-render instead of using Vega/D3 in the visual

- **Payload size.** D3 minified is ~280KB; d3-sankey is another 8KB. A
  rendered SVG with this specific flow shape is ~19KB. The difference
  matters because the entire HTML string crosses a measure boundary on
  every interaction.
- **No runtime.** The pre-rendered SVG depends on nothing. No CDN, no
  inline JS bundle, no Vega evaluation. It loads instantly.
- **Aesthetic precision.** The hand-coded Python layout lets us pick
  exactly how the gradient palette assigns colours by source-country
  rank (top 1 = Netflix red, top 2 = amber, top 3 = sky blue, the
  remaining 12 = muted grey). D3-sankey's defaults would have required
  more configuration than the pre-render itself.

### What it gives up

- Tooltips. The pre-rendered SVG has CSS `:hover` opacity changes, but
  the rich Power BI tooltip pop-over you'd get from a Deneb mark is
  gone. For a static portfolio piece this is acceptable; for an
  exploration tool it wouldn't be.
- Live updates. If the underlying counts changed, you'd need to re-run
  the Python script and reload the table. For a frozen Kaggle snapshot,
  fine.

---

## Layout responsiveness lessons

The first version of every visual hardcoded pixel sizes. The second
version of every visual used responsive sizing. The cost of getting
this wrong is the entire dashboard turning into a manual layout
exercise every time you resize a tile.

The recipe that ended up working everywhere:

- **HTML Content visuals**: `html, body { width: 100%; height: 100%; }`
  on the root and `display: flex` on the wrapper element. SVG with
  `viewBox` and `width="100%" height="100%"`. Never a fixed `width:
  280px` on a card — use `flex: 1; min-width: 0`.
- **Deneb specs**: `"autosize": {"type": "fit", "contains": "padding",
  "resize": true}` plus `"width": {"signal": "width"}` /
  `"height": {"signal": "height"}` so the spec adapts to the container.
- **Number sizing**: `clamp(40px, 4.4vw, 62px)` so KPI numbers scale
  with viewport without hitting unreadable extremes.

Once these are in place, you can drag a visual's corner in Power BI
Desktop and the contents reflow correctly instead of clipping or
ghost-stretching.

---

## What I'd do differently in v2

- **Cross-filtering.** None of the custom visuals talk to each other.
  Clicking "United States" in the Sankey should narrow the beeswarm.
  This requires either bookmarks bound to slicer states or moving to
  Deneb specs that respect Power BI selections (Deneb supports
  `pbiContext.selection` patterns that were out of scope for this version).
- **Tooltip parity.** The beeswarm has a Vega tooltip, the Sankey has
  CSS-only hover, the KPI cards have nothing. Three different
  experiences in one dashboard. v2 should pick one.
- **Live top-3 lists.** The Country and Genre cards have hard-coded top
  3 lists. The DAX patterns to make them dynamic (CONCATENATEX over
  TOPN) are sketched as comments in `dax/kpi-card-countries.dax`; just
  hadn't shipped yet.
- **Mobile layout.** Power BI Mobile renders the desktop layout by
  default. Custom visuals usually look terrible at narrow widths. A
  proper mobile layout would stack the KPI cards vertically, hide the
  Sankey (which doesn't compress well), and keep the beeswarm and
  header.
