"""
Aggregate preview data for every HTML visual.

Reads data/clean/*.parquet and writes one JS file per visual into
previews/data/. Using .js (not .json) because HTML previews need to
work with the file:// protocol when double-clicked — fetch() is blocked
there, but <script src=...> loads fine.

Each output file defines a global: window.VIZ_DATA = {...}.

Run: python notebooks/03_build_preview_data.py
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
CLEAN = REPO_ROOT / "data" / "clean"
CLEAN_PBI = CLEAN / "for_powerbi"
OUT = REPO_ROOT / "previews" / "data"
OUT_SPECS = REPO_ROOT / "previews" / "specs"
DENEB = REPO_ROOT / "powerbi" / "deneb"
HTML_CONTENT = REPO_ROOT / "powerbi" / "html-content"
OUT.mkdir(parents=True, exist_ok=True)
OUT_SPECS.mkdir(parents=True, exist_ok=True)
CLEAN_PBI.mkdir(parents=True, exist_ok=True)
HTML_CONTENT.mkdir(parents=True, exist_ok=True)


def _emit(name: str, payload) -> None:
    # Write as a JS file assigning to window.VIZ_DATA. Pretty-printed so it
    # is readable/diff-friendly in git; the payload is small (<50KB for
    # every visual we plan).
    js = f"window.VIZ_DATA = {json.dumps(payload, ensure_ascii=False, indent=2)};\n"
    (OUT / f"{name}.js").write_text(js, encoding="utf-8")
    print(f"[write] previews/data/{name}.js ({len(js):,} bytes)")


def _wrap_spec(name: str) -> None:
    # Read the canonical Vega-Lite JSON from powerbi/deneb/ and wrap it as
    # a JS file the preview HTML can load via <script src=...>. Keeps the
    # JSON the single source of truth (same file copy-pasted into Deneb).
    spec_path = DENEB / f"{name}.json"
    if not spec_path.exists():
        return
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    js = f"window.VEGA_SPEC = {json.dumps(spec, ensure_ascii=False, indent=2)};\n"
    (OUT_SPECS / f"{name}.js").write_text(js, encoding="utf-8")
    print(f"[write] previews/specs/{name}.js ({len(js):,} bytes)")


def build_kpi_summary(titles: pd.DataFrame, tc: pd.DataFrame, tg: pd.DataFrame) -> dict:
    total = len(titles)
    type_counts = titles["type"].value_counts()
    movies_n = int(type_counts.get("Movie", 0))
    tv_n = int(type_counts.get("TV Show", 0))

    # Top 3 countries by distinct title count (bridge-aware so multi-country
    # titles contribute to each country they belong to).
    top_countries = (
        tc.groupby("country")["show_id"]
        .nunique()
        .sort_values(ascending=False)
        .head(3)
        .reset_index()
        .to_dict(orient="records")
    )

    # Genres: KPI is the raw-category count (honest to the dataset), but
    # the top-3 list uses macro buckets so the viewer isn't distracted by
    # the redundancy of "International Movies" + "International TV Shows".
    top_macros = (
        tg.groupby("genre_macro")["show_id"]
        .nunique()
        .sort_values(ascending=False)
        .head(3)
        .reset_index()
        .rename(columns={"genre_macro": "name"})
        .to_dict(orient="records")
    )

    return {
        "total_titles": total,
        "movies": {"count": movies_n, "pct": round(movies_n / total * 100, 1)},
        "tv_shows": {"count": tv_n, "pct": round(tv_n / total * 100, 1)},
        "countries": {
            "total": int(tc["country"].nunique()),
            "top3": [{"name": r["country"], "count": int(r["show_id"])} for r in top_countries],
        },
        "genres": {
            "total": int(tg["genre"].nunique()),
            "top3": [{"name": r["name"], "count": int(r["show_id"])} for r in top_macros],
        },
    }


def build_calendar_heatmap(titles: pd.DataFrame) -> list[dict]:
    """One record per (year, week) from 2015 to Sep 2021. Week index uses
    doy//7 so columns align year-to-year. Zero-count weeks are kept so the
    grid has no holes (grey cells preserve rhythm of the viz).

    Fields: year, week (0-52), count, week_start (ISO date of the week's
    Monday, for tooltip context).
    """
    adds = titles.dropna(subset=["date_added"]).copy()
    adds = adds[adds["date_added"].dt.year >= 2015].copy()

    # Simple week index that aligns columns year-to-year. It is not ISO
    # week — ISO rolls weeks across Dec/Jan boundaries, which would put
    # some 2016 cells into 2015's row.
    adds["year"] = adds["date_added"].dt.year
    adds["week"] = ((adds["date_added"].dt.dayofyear - 1) // 7).astype(int)

    weekly = adds.groupby(["year", "week"]).size().rename("count").reset_index()

    # Dense grid: every (year, week 0..52) pair, filled with 0 if missing.
    years = list(range(2015, 2022))
    grid = pd.MultiIndex.from_product([years, range(53)], names=["year", "week"]).to_frame(index=False)
    full = grid.merge(weekly, on=["year", "week"], how="left")
    full["count"] = full["count"].fillna(0).astype(int)

    # Clip tail of 2021 — data only runs to 2021-09-25 (week ~38). Weeks
    # after that never existed in the dataset; marking them negative lets
    # Vega hide them via a filter transform.
    last_date = pd.Timestamp("2021-09-25")
    last_week_2021 = (last_date.dayofyear - 1) // 7
    mask = (full["year"] == 2021) & (full["week"] > last_week_2021)
    full = full[~mask].copy()

    # Human-readable date anchor for the tooltip — first day of that week
    # index within the year (approximation: Jan 1 + week*7 days).
    jan1 = pd.to_datetime(full["year"].astype(str) + "-01-01")
    full["week_start"] = (jan1 + pd.to_timedelta(full["week"] * 7, unit="D")).dt.strftime("%b %d, %Y")

    return full[["year", "week", "count", "week_start"]].to_dict(orient="records")


def build_beeswarm(titles: pd.DataFrame) -> list[dict]:
    """One record per title: minimal fields the beeswarm needs. Vega's
    `force` transform does the collision packing in-browser."""
    df = titles[titles["release_year"] >= 1945][[
        "title", "release_year", "audience", "type"
    ]].copy()
    # Skip the "Unknown" audience (only 90 titles, noisy at the top of
    # the chart and unhelpful analytically).
    df = df[df["audience"].isin(["Kids", "Teens", "Adults"])]
    return df.to_dict(orient="records")


def build_country_genre_sankey(titles: pd.DataFrame, tc: pd.DataFrame, tg: pd.DataFrame) -> dict:
    """Nodes + links for a country -> macro-genre Sankey.
    Top 15 countries (by distinct-title count) on the left, top 10
    macros on the right, link weight = distinct titles in that pair.
    """
    TOP_COUNTRIES = 15
    TOP_MACROS = 10

    top_countries = (
        tc.groupby("country")["show_id"].nunique()
        .sort_values(ascending=False).head(TOP_COUNTRIES).index.tolist()
    )
    top_macros = (
        tg.groupby("genre_macro")["show_id"].nunique()
        .sort_values(ascending=False).head(TOP_MACROS).index.tolist()
    )

    # Join country bridge with genre bridge on show_id, filter to top,
    # dedupe per (country, macro) pair (a title with multiple genres
    # in the same macro must count once per country-macro combination).
    joined = tc[tc["country"].isin(top_countries)].merge(
        tg[tg["genre_macro"].isin(top_macros)][["show_id", "genre_macro"]],
        on="show_id", how="inner"
    ).drop_duplicates(subset=["show_id", "country", "genre_macro"])

    flows = (
        joined.groupby(["country", "genre_macro"])
        .size()
        .reset_index(name="count")
    )

    # Sort nodes by total flow so d3-sankey stacks them sensibly.
    country_totals = flows.groupby("country")["count"].sum().sort_values(ascending=False)
    macro_totals = flows.groupby("genre_macro")["count"].sum().sort_values(ascending=False)

    nodes = (
        [{"name": c, "side": "source"} for c in country_totals.index]
        + [{"name": m, "side": "target"} for m in macro_totals.index]
    )
    # Build an index-by-name map so the links can use node indexes
    # (d3-sankey's expected format).
    idx = {n["name"]: i for i, n in enumerate(nodes)}
    links = [
        {"source": idx[row.country], "target": idx[row.genre_macro], "value": int(row.count)}
        for row in flows.itertuples()
    ]
    return {"nodes": nodes, "links": links}


def render_sankey_svg_html(data: dict) -> str:
    """Pre-render a Sankey as a static SVG + hover CSS, no JS runtime needed.
    Output is ready to embed in Power BI HTML Content visual (zero external deps).
    Implements a minimal Sankey layout in pure Python.
    """
    W, H = 960, 640
    NODE_W = 11
    NODE_PAD = 11
    # Balance left/right margins so the chart (source column + links + target
    # column + labels on both sides) is horizontally centered inside the SVG.
    MARGIN_L = 150
    MARGIN_R = 150
    PAD_TOP = 18
    CHART_W = W - MARGIN_L - MARGIN_R
    CHART_H = H - PAD_TOP - 22

    nodes = [dict(n) for n in data["nodes"]]
    links = [dict(l) for l in data["links"]]

    # Index and initialise
    for i, n in enumerate(nodes):
        n["idx"] = i
        n["value"] = 0
    for l in links:
        nodes[l["source"]]["value"] += l["value"]
        nodes[l["target"]]["value"] += l["value"]

    sources = sorted([n for n in nodes if n["side"] == "source"], key=lambda n: -n["value"])
    targets = sorted([n for n in nodes if n["side"] == "target"], key=lambda n: -n["value"])

    total = max(sum(n["value"] for n in sources), sum(n["value"] for n in targets))
    total_pad = max(len(sources), len(targets)) * NODE_PAD - NODE_PAD
    scale = (CHART_H - total_pad) / total

    # Position source column
    y = PAD_TOP
    for n in sources:
        n["x0"] = MARGIN_L
        n["x1"] = MARGIN_L + NODE_W
        n["y0"] = y
        n["y1"] = y + n["value"] * scale
        y = n["y1"] + NODE_PAD

    # Position target column
    y = PAD_TOP
    for n in targets:
        n["x0"] = W - MARGIN_R - NODE_W
        n["x1"] = W - MARGIN_R
        n["y0"] = y
        n["y1"] = y + n["value"] * scale
        y = n["y1"] + NODE_PAD

    for n in nodes:
        n["src_offset"] = n.get("y0", 0)
        n["tgt_offset"] = n.get("y0", 0)

    # Sort links so stacking feels natural (source order then target order)
    links_sorted = sorted(
        links,
        key=lambda l: (nodes[l["source"]]["y0"], nodes[l["target"]]["y0"]),
    )

    # --- Color-by-source-country --------------------------------------
    # Top 3 source countries get distinct palette slots so flows become
    # traceable; everything else gets muted so the chart doesn't collapse
    # into an unreadable red texture.
    palette = {
        0: "#E50914",  # rank 1 - Netflix red
        1: "#F5A623",  # rank 2 - amber
        2: "#7DD3FC",  # rank 3 - sky blue (matches beeswarm TV color for consistency)
    }
    OTHER_COLOR = "#5a5a5a"
    source_rank = {n["name"]: i for i, n in enumerate(sources)}  # sources is sorted desc
    for n in sources:
        rank = source_rank[n["name"]]
        n["color"] = palette.get(rank, OTHER_COLOR)
    for n in targets:
        n["color"] = "rgba(255,255,255,.22)"

    paths_svg, nodes_svg, labels_svg = [], [], []
    for l in links_sorted:
        s = nodes[l["source"]]
        t = nodes[l["target"]]
        w = l["value"] * scale
        y_s = s["src_offset"] + w / 2
        y_t = t["tgt_offset"] + w / 2
        s["src_offset"] += w
        t["tgt_offset"] += w
        x_s = int(s["x1"])
        x_t = int(t["x0"])
        cx = (x_s + x_t) // 2
        d = f"M{x_s},{int(y_s)}C{cx},{int(y_s)} {cx},{int(y_t)} {x_t},{int(y_t)}"
        paths_svg.append(
            f'<path class="l" d="{d}" stroke="{s["color"]}" '
            f'stroke-width="{max(1, int(w))}"/>'
        )

    for n in nodes:
        side = n["side"]
        fill = n["color"]
        nodes_svg.append(
            f'<rect x="{int(n["x0"])}" y="{int(n["y0"])}" '
            f'width="{int(n["x1"]-n["x0"])}" height="{max(1, int(n["y1"]-n["y0"]))}" '
            f'fill="{fill}"/>'
        )
        x = int(n["x0"]) - 12 if side == "source" else int(n["x1"]) + 12
        anchor = "end" if side == "source" else "start"
        yc = int((n["y0"] + n["y1"]) / 2)
        labels_svg.append(
            f'<text class="nl" x="{x}" y="{yc-8}" text-anchor="{anchor}">{n["name"]}</text>'
            f'<text class="nc" x="{x}" y="{yc+9}" text-anchor="{anchor}">{int(n["value"]):,}</text>'
        )

    # --- Legend row at the top-left, naming the 3 highlighted sources --
    legend_items = []
    lx = MARGIN_L
    for rank in range(min(3, len(sources))):
        country = sources[rank]["name"]
        color = palette[rank]
        legend_items.append(
            f'<g transform="translate({lx},-4)">'
            f'<rect x="0" y="-10" width="13" height="13" rx="2" fill="{color}"/>'
            f'<text x="20" y="0" class="lg">{country}</text>'
            f"</g>"
        )
        lx += 170
    legend_items.append(
        f'<g transform="translate({lx},-4)">'
        f'<rect x="0" y="-10" width="13" height="13" rx="2" fill="{OTHER_COLOR}"/>'
        f'<text x="20" y="0" class="lg">Other countries</text>'
        f"</g>"
    )

    style = (
        "html{width:100%;height:100%}"
        "body{margin:0;padding:0;background:#16161D;color:#F5F5F7;"
        "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;"
        "width:100%;height:100%;min-height:100vh;"
        "display:flex;align-items:center;justify-content:center}"
        "svg{display:block;width:100%;height:100%}"
        ".l{fill:none;stroke-opacity:.4;transition:stroke-opacity .15s}"
        ".l:hover{stroke-opacity:.9}"
        ".nl{fill:#F5F5F7;font-size:16px;font-weight:500;dominant-baseline:middle}"
        ".nc{fill:#52525B;font-size:13px;dominant-baseline:middle;font-variant-numeric:tabular-nums}"
        ".lg{fill:#A1A1AA;font-size:15px;dominant-baseline:middle;letter-spacing:.04em}"
        "rect{transition:opacity .15s;cursor:pointer}"
        "rect:hover{opacity:.85}"
    )

    # Responsive: viewBox defines intrinsic aspect, SVG fills container at
    # any size. preserveAspectRatio "xMidYMid meet" keeps the chart centered
    # when the container aspect differs.
    return (
        f"<!DOCTYPE html><html><head><style>{style}</style></head><body>"
        f'<svg viewBox="0 0 {W} {H+32}" preserveAspectRatio="xMidYMid meet" '
        f'width="100%" height="100%" style="display:block">'
        f'<g transform="translate(0,16)">{"".join(legend_items)}</g>'
        f'<g transform="translate(0,32)">'
        f"{''.join(paths_svg)}"
        f"{''.join(nodes_svg)}"
        f"{''.join(labels_svg)}"
        f"</g></svg></body></html>"
    )


def main() -> None:
    titles = pd.read_parquet(CLEAN / "titles.parquet")
    tc = pd.read_parquet(CLEAN / "title_country.parquet")
    tg = pd.read_parquet(CLEAN / "title_genre.parquet")

    _emit("kpi-summary", build_kpi_summary(titles, tc, tg))
    _emit("calendar-heatmap", build_calendar_heatmap(titles))
    _wrap_spec("calendar-heatmap")
    _emit("beeswarm", build_beeswarm(titles))
    _wrap_spec("beeswarm")

    sankey_data = build_country_genre_sankey(titles, tc, tg)
    _emit("country-genre-sankey", sankey_data)

    # Power BI artifacts -----------------------------------------------------
    # Weekly heatmap data as a parquet for easy import into the PBI model.
    cal = pd.DataFrame(build_calendar_heatmap(titles))
    cal.to_parquet(CLEAN_PBI / "calendar_weekly.parquet", index=False)
    print(f"[write] data/clean/for_powerbi/calendar_weekly.parquet ({len(cal):,} rows)")

    # Sankey pre-rendered as static SVG+CSS — zero runtime deps for PBI.
    sankey_html = render_sankey_svg_html(sankey_data)
    (HTML_CONTENT / "country-genre-sankey.html").write_text(sankey_html, encoding="utf-8")
    print(f"[write] powerbi/html-content/country-genre-sankey.html ({len(sankey_html):,} bytes)")


if __name__ == "__main__":
    main()
