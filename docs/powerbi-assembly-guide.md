# Power BI Assembly Guide — CatalogLab

This guide walks you through assembling the single-page Netflix dashboard
in Power BI Desktop. Expect ~60–90 minutes of work if you follow in order.

**The 4 visuals:**

| # | Visual | How it renders in Power BI |
|---|---|---|
| 1 | Hero KPI Cards | HTML Content visual + DAX measure |
| 2 | Calendar Heatmap (weekly) | Deneb (Vega-Lite) |
| 3 | Beeswarm | Deneb (Vega) |
| 4 | Country → Genre Sankey | HTML Content visual (Power Query loads a local HTML file) |

---

## 0. Prerequisites

- **Power BI Desktop** (free, Windows-only). Install from Microsoft Store or download at powerbi.microsoft.com
- **Parquet support** is native in Power BI Desktop — nothing to install
- A fresh `.pbix` file (File → New)

**Gotcha:** If the AppSource marketplace is blocked by your tenant admin,
both custom visuals below can be sideloaded from `.pbiviz` files downloaded
from the vendor sites.

---

## 1. Install the two custom visuals

In Power BI Desktop:

1. Click the **…** on the Visualizations pane → **Get more visuals**
2. Search for and install:
   - **Deneb** (by Daniel Marsh-Patrick) — for Vega / Vega-Lite
   - **HTML Content** (by Daniel Marsh-Patrick) — for custom HTML

Both will appear as new icons in the Visualizations pane.

---

## 2. Import the data (4 Parquet files)

1. **Home → Get data → More… → File → Parquet**
2. Import **each** of these four files, one at a time:
   - `data/clean/titles.parquet`
   - `data/clean/title_country.parquet`
   - `data/clean/title_genre.parquet`
   - `data/clean/for_powerbi/calendar_weekly.parquet`
3. For each, click **Load** (no transformation needed — these were cleaned in Python already)

After loading, the Data pane on the right shows 4 tables.

**Gotcha:** if Power BI complains "column `date_added` is not a Date type",
go to Power Query Editor → right-click the column → **Change type → Date/Time**.
Apply & close.

---

## 3. Create the relationships

1. **Model view** (left side, third icon)
2. Drag `titles[show_id]` → `title_country[show_id]` (creates 1:* relationship)
3. Drag `titles[show_id]` → `title_genre[show_id]` (same)
4. Leave cross-filter direction as **Single** (default). We do **not** want
   bidirectional — it invites DAX confusion and we don't need it.

`calendar_weekly` stays unrelated (it is a standalone table that feeds the
heatmap directly). That is fine.

---

## 4. Create the DAX measures

1. Data view → **Table tools → New measure** (or right-click `titles` → New measure)
2. Copy each of these files from `dax/` and paste one at a time.
   Every file has its full measure definition plus a sanity-check number
   so you can verify each one as you go.

Order (they build on each other):

1. `01_total_titles.txt` → expect **8,807**
2. `02_movies_count.txt` → expect **6,131**
3. `03_tv_shows_count.txt` → expect **2,676**
4. `04_countries_covered.txt` → expect **122**
5. `05_genres_unique.txt` → expect **42**
6. `06_hero_cards_html.txt` → returns the HTML for Visual 1

**Quick verification**: drop each measure into a default **Card** visual
temporarily. Confirm the number. Delete the card before moving on.

All measures live on the `titles` table (pick it when creating).

---

## 5. Build Visual 1 — Hero KPI Cards

1. Insert an **HTML Content** visual (from Visualizations pane)
2. With the visual selected, drag the measure `Hero Cards HTML` to the **Values** well
3. **Format pane → General → Title**: off (our HTML has its own title)
4. **Format pane → General → Background**: `#0B0B0F` (matches the cards)
5. Resize: **width ~1150px, height ~240px**, anchor at the top of the page

**Expected:** 4 dark cards with Netflix-red icons; donut shows 69.6% / 30.4%.

**If you see raw HTML** instead of rendered cards → the HTML Content visual
isn't the right one. Make sure it's by **Daniel Marsh-Patrick**, not one of
the lookalikes.

---

## 6. Build Visual 2 — Calendar Heatmap (Deneb, Vega-Lite)

1. Insert a **Deneb** visual
2. Drag these four fields from `calendar_weekly` onto **Values** (order matters for readability only):
   - `year` (as Don't summarize)
   - `week` (Don't summarize)
   - `count` (Don't summarize) — keep as "Sum of count" if PBI aggregates, that is OK because the data is already 1 row per (year, week)
   - `week_start` (Don't summarize)
3. Click the Deneb visual's **Edit** icon on its header (pencil)
4. Switch the provider at the top from "Vega" to **Vega-Lite**
5. Paste the entire contents of `deneb/calendar-heatmap.json` into the spec editor
6. Click **Apply**
7. If the chart does not render, check the Dataset tab in Deneb: the data
   name in the spec is `"dataset"` — Deneb wires this automatically to the
   fields you added to Values.

**Size:** width ~800px, height ~220px. Place below the KPI row.

**Gotcha:** Deneb may complain about `config.axis` setting if the spec has
Vega properties inside a Vega-Lite context. This spec is pure Vega-Lite,
no mixing.

---

## 7. Build Visual 3 — Beeswarm (Deneb, Vega)

1. Insert another **Deneb** visual
2. Drag these four fields from `titles` onto **Values**:
   - `title`
   - `release_year`
   - `audience`
   - `type`
3. **Important:** For each field, right-click and set **Don't summarize** —
   otherwise PBI will send aggregated rows to Deneb and the force
   simulation will see the wrong cardinality
4. In the visual's filter pane, filter `audience` to: Kids, Teens, Adults
   (exclude Unknown; the Vega spec also filters but this trims the data sent)
5. Edit → provider **Vega** (not Vega-Lite!) → paste `deneb/beeswarm-release-audience.json` → Apply

**Size:** width ~800px, height ~500px. Place next to the heatmap or below it.

**First render takes 3–5 seconds** (force simulation over ~8k points).
Subsequent renders are cached.

**If the dots don't pack (just form a straight line):** the `xf`/`yf`
formula transforms need the scales defined. That is in the spec — verify
no edits broke the scales section.

---

## 8. Build Visual 4 — Country → Genre Sankey (HTML Content)

The Sankey SVG is pre-rendered in Python (`html/country-genre-sankey.html`)
so there is no D3 or Vega runtime to worry about. Two ways to wire it up —
pick one:

### 8a. Easy path — load the HTML via Power Query

1. Home → **Transform data** (opens Power Query Editor)
2. **Home → New Source → Blank Query**
3. Open the Advanced Editor, paste:

    ```m
    let
        Source = Text.FromBinary(File.Contents("C:\path\to\cataloglab\html\country-genre-sankey.html")),
        Table  = Table.FromRows({{Source}}, {"html"})
    in
        Table
    ```

4. Rename the query `sankey_table`. Close & Apply.
5. Insert an HTML Content visual. Drag `sankey_table[html]` to **Values**.

**Gotcha:** when you move the .pbix to another machine, that absolute
path breaks. For publishing to Power BI Service, embed the HTML via
option 8b below instead.

### 8b. Portable path — DAX measure with HTML inlined

1. Open `html/country-genre-sankey.html` in VSCode
2. Select all, copy
3. Paste into a text tool that doubles every `"` into `""` (VSCode find
   `"` → replace `""` in the selection)
4. Create a measure on `titles`:

    ```
    Sankey HTML = "<paste-here>"
    ```

5. Wire that measure to an HTML Content visual

**Size:** width ~1150px, height ~440px. Place at the bottom of the page.

---

## 9. Page layout

Set the page to **16:9** custom size 1920×1080 (**View → Page settings → Type → Custom, Width 1920, Height 1080**) for best fit.

Suggested placement:

```
┌────────────────────────────────────────────────────────┐
│ [Visual 1 — Hero KPI Cards]      full width, ~240 tall │
├──────────────────────────────┬─────────────────────────┤
│ [Visual 2 — Calendar Heatmap]│ [Visual 3 — Beeswarm]   │
│ ~60% width                   │ ~40% width              │
├──────────────────────────────┴─────────────────────────┤
│ [Visual 4 — Country → Genre Sankey]   full width       │
└────────────────────────────────────────────────────────┘
```

**Page background:** `#0B0B0F` (matches visuals). Format pane → Page background.

---

## 10. Final polish

- Hide page navigation (we only have 1 page)
- Title at top: "CatalogLab — What's in it, and how it grew"
  (optional: add as a textbox in dark grey)
- Set tooltips: ensure all visuals have hover tooltips firing (they do by default)
- Export as .pbix and also **File → Export → Export to PDF** for a shareable snapshot

---

## Troubleshooting reference

| Symptom | Likely cause | Fix |
|---|---|---|
| "Cannot connect" on Parquet import | Older PBI version | Update to May 2023 or later |
| Relationships show * : * | PBI detected duplicate show_id (it should not) | Check the cleaning script ran cleanly; re-import the parquets |
| Deneb shows `"No data"` | Fields not set to Don't summarize | Right-click each field in Values → Don't summarize |
| Beeswarm dots in a line, no packing | `scale('x', ...)` expression failed | Make sure the spec hasn't been trimmed; check scales section exists |
| HTML Content shows raw HTML text | Wrong custom visual picked | Use the one by Daniel Marsh-Patrick |
| Measure result is ERROR on Hero HTML | One of the underlying measures isn't created yet | Confirm 01–05 measures exist |
| Sankey file path broken after copy | Absolute path in Power Query | Switch to DAX inline method (8b) |

---

## When you publish (optional)

1. Sign in to Power BI Service
2. **Home → Publish** → choose workspace
3. Dataset refresh: only needed if you update the Parquet files (then
   configure a data gateway for the local files)
