# CatalogLab — Netflix Catalog Analytics in Power BI

A two-page Power BI report built without any native visuals. Every chart,
card and header on the canvas is drawn with HTML, SVG, DAX-generated
content, or Deneb (Vega / Vega-Lite) specifications.

![Animated landing page transitioning into the dashboard](screenshots/animation.gif)

> The GIF above shows the cinematic intro on page 1, followed by the
> analytical dashboard on page 2.

---

## Overview

This is a self-imposed constraint project: **rebuild a complete Power BI
report without using any native visual type.** No bar charts, no treemaps,
no native KPI cards, no built-in line charts. Every element is drawn from
scratch with the HTML Content visual, Deneb (the custom visual that runs
Vega and Vega-Lite specifications), and DAX measures that return HTML
strings.

CatalogLab uses the [Netflix Titles dataset](https://www.kaggle.com/datasets/shivamb/netflix-shows)
because it is rich in dimensions (countries, genres, ratings, dates, cast)
but small enough to fit cleanly into a single `.pbix` file.

> **Data scope:** the dataset is **catalog metadata** — what is available
> on Netflix, when it was added, and how it is classified. It is **not
> viewership data**. Netflix does not release viewership at this
> granularity.

---

## Report contents

### Page 1 — Animated landing page

![Landing page screenshot](screenshots/landing-page.png)

A cinematic intro: rising bars, a gradient growth line that draws itself,
the "Netflix Streaming Analytics" wordmark fading in, three live KPIs
(titles / directors / countries), a glowing "Access Dashboard" call to
action, and a subtle starfield. All of it is SVG driven by SMIL
animations inside a single DAX measure.

### Page 2 — Analytical dashboard

![Dashboard screenshot](screenshots/dashboard.png)

Five components, none of them native:

| Region | What it is | How it is rendered |
|---|---|---|
| **Editorial header** | Netflix-red "N" tile, "Netflix Catalog." wordmark, tag line, four secondary figures (Peak Year, Busiest Week, Avg Movie, Coverage) | DAX-generated HTML + SVG, served by HTML Content |
| **KPI row** | Four cards: Total Titles, Content Mix donut, Countries (with top 3), Genres (with top 3) | DAX-generated HTML + SVG, served by HTML Content |
| **Country → Genre Sankey** | Top 15 producing countries flowing into the top 10 macro-genres; link width = title count; top 3 sources colour-coded | Layout pre-computed in Python, emitted as static SVG, loaded into the model via Power Query, served by HTML Content |
| **Beeswarm** | One dot per title, X = release year, Y = audience tier (Kids / Teens / Adults), shape = type (circle Movie, triangle TV) | Deneb specification running Vega's `force` transform on about 8,700 dots |

---

## Tech stack

**Power BI**
- Power BI Desktop (DAX, Power Query / M, data modelling)
- Deneb custom visual (Daniel Marsh-Patrick) for Vega and Vega-Lite specifications
- HTML Content custom visual (Daniel Marsh-Patrick) for the DAX-driven
  HTML cards and the pre-rendered Sankey

**Custom rendering**
- HTML and SVG embedded inside DAX measures
- Vega `force` transform for beeswarm packing
- Hand-written Python Sankey layout (cubic-Bézier link routing,
  proportional node heights)

**Data preparation**
- Python 3.10+ with pandas and pyarrow for the cleaning pipeline
- Parquet as the intermediate format consumed by Power BI

---

## Dataset

- **Source:** [Netflix Titles, by Shivam Bansal on Kaggle](https://www.kaggle.com/datasets/shivamb/netflix-shows)
- **Volume:** 8,807 titles, 122 distinct countries, 42 raw genres,
  about 13 years of Netflix add dates (January 2008 – September 2021)
- **Nature:** **catalog metadata only.** Each row describes one title on
  the platform: its type (movie or TV show), release year, the date
  Netflix added it, the cast, the director, the rating, and the category
  tags. There is no viewership, watch time, retention or rating data.

---

## Repository structure

```
cataloglab/
├── README.md                       — this file
├── LICENSE                         — MIT
├── .gitignore
│
├── pbix/
│   └── cataloglab.pbix             — the Power BI report
│
├── screenshots/                    — image assets, see screenshots/README.md
│   ├── landing-page.png
│   ├── dashboard.png
│   └── animation.gif
│
├── dax/
│   ├── scalar-measures.dax         — Total Titles, Movies Count, etc.
│   ├── landing-page.dax            — the animated intro banner
│   ├── editorial-header.dax        — page 2 masthead
│   ├── kpi-cards-combined.dax      — single measure rendering all four KPI cards
│   ├── kpi-card-total-titles.dax   — reference snippet for card 1
│   ├── kpi-card-content-mix.dax    — reference snippet for card 2
│   ├── kpi-card-countries.dax      — reference snippet for card 3
│   ├── kpi-card-genres.dax         — reference snippet for card 4
│   └── sankey-html.dax             — the measure that loads the SVG
│
├── deneb/
│   └── beeswarm-release-audience.json  — Vega specification for the beeswarm
│
├── html/
│   └── country-genre-sankey.html   — pre-rendered Sankey SVG
│
├── python/
│   ├── 01-data-profiling.py        — schema, nulls and cardinality report
│   ├── 02-data-cleaning.py         — repairs, type splits, bridge tables
│   └── 03-build-aggregations.py    — preview data and Sankey SVG renderer
│
└── docs/
    ├── technical-decisions.md      — longer-form rationale and tradeoffs
    ├── data-profile.md             — auto-generated by 01-data-profiling.py
    └── powerbi-assembly-guide.md   — step-by-step assembly notes
```

---

## How to explore the report

### Open the `.pbix` locally

1. **Install [Power BI Desktop](https://powerbi.microsoft.com/desktop/)** — free, Windows only.
2. **Install the two custom visuals** from the Power BI Marketplace
   (`…` menu on the Visualizations pane → *Get more visuals*):
   - **Deneb** (by Daniel Marsh-Patrick)
   - **HTML Content** (by Daniel Marsh-Patrick)
3. Open `pbix/cataloglab.pbix`.
4. The model embeds the cleaned Parquet data. The Sankey helper table
   points to an absolute file path, so repoint it through
   Transform Data → query `sankey_html_table` → Source step, and point
   it at your local copy of `html/country-genre-sankey.html`.

### Regenerate everything from scratch

```bash
# Python 3.10+, pandas 2+, pyarrow
pip install pandas pyarrow

# Download netflix_titles.csv from Kaggle and place it at
# data/raw/netflix_titles.csv (relative to the python/ scripts).

python python/01-data-profiling.py      # → docs/data-profile.md
python python/02-data-cleaning.py       # → cleaned parquet files
python python/03-build-aggregations.py  # → previews and Sankey SVG
```

The output of step 3 (`html/country-genre-sankey.html`) feeds the Sankey
visual in Power BI.

---

## Technical highlights

### HTML and SVG inside DAX measures

The HTML Content visual takes a single field as input. If that field
returns an HTML string, the visual renders it. A DAX measure can therefore
act as a small template engine: it concatenates HTML, embeds
`FORMAT(value, "#,##0", "en-US")` calls for live numbers, and applies CSS
classes that respond to the data. The KPI cards and the editorial header
are both single-measure HTML strings. See `dax/editorial-header.dax` and
`dax/kpi-cards-combined.dax`.

An important detail: passing `"en-US"` explicitly to `FORMAT()` forces
US-style number formatting (comma thousands separator, dot decimal)
regardless of the model's regional settings. Without it, localised models
render `8,807` as `8.807`, which international readers misread as `8.8`.

### Deneb for the beeswarm

A beeswarm with about 8,700 individually placed points is beyond Power
BI's native scatter visual, because there is no force-packing primitive.
The specification uses Vega's `force` transform (collision plus x/y
attraction) with `static: true`, so the simulation runs once at load time
and the result is cached. See `deneb/beeswarm-release-audience.json` and
`docs/technical-decisions.md`.

### Pre-rendering the Sankey in Python

Most Sankey diagrams in Power BI either use a marketplace custom visual or
load D3 and d3-sankey at runtime. Both options have payload and styling
constraints. This project pre-computes the entire Sankey layout in Python:
node positions, link Béziers, and colours assigned by source-country rank.
It emits a self-contained SVG of about 19 KB. Power BI loads that string
into a one-row helper table and renders it, with no JavaScript runtime in
the visual.

The renderer is `render_sankey_svg_html` in
`python/03-build-aggregations.py`. The output is
`html/country-genre-sankey.html`.

---

## Tradeoffs and lessons

**Limitations of this approach:**

- **Debugging is slow.** Iterating on a DAX-generated HTML string needs a
  measure refresh on every change. Vega specifications in Deneb are easier
  because the visual has an editor with live preview, but errors remain
  less obvious than in a browser console.
- **No cross-filtering.** Native Power BI visuals interact with each other
  out of the box. Custom HTML rendered inside HTML Content is one-way:
  data flows in, but a click on the rendered HTML does not propagate
  selections back to the report. Bridging this needs bookmarks or Deneb
  specifications with `pbiContext.selection`. This version has neither.
- **Layout flexibility costs upfront work.** Hardcoded pixel dimensions
  inside the HTML or the Vega specification must be re-tuned on every
  resize. Responsive sizing (`width: 100%`, `viewBox`,
  `"width": {"signal": "width"}`) must be in place from the start.

**When the approach is worth it:** when the visual genuinely does not
exist natively (force-packed beeswarm, custom-routed Sankey, animated
intro), or when editorial typography is part of the deliverable.

**When it is not:** when a native column chart conveys the same insight in
a fraction of the time. Most dashboards fall into this case. This project
is the exception.

---

## Notes

- This is a portfolio project, not production code. Some shortcuts
  (hardcoded top 3 lists, an absolute file path in the Sankey helper
  table) reflect that scope.
- Not affiliated with Netflix, Inc.

---

## License

MIT. See [LICENSE](LICENSE).
