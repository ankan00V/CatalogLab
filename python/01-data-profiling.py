"""
Data profiling for Netflix Titles dataset.

One-shot script: reads data/raw/netflix_titles.csv, computes schema / null /
cardinality / delimiter diagnostics, and writes a human-readable report to
docs/data-profile.md that we will reference when designing the star schema.

Run from repo root:  python notebooks/01_profiling.py
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pandas as pd

# Anchor all paths to the repo root so the script works regardless of CWD.
REPO_ROOT = Path(__file__).resolve().parent.parent
RAW_CSV = REPO_ROOT / "data" / "raw" / "netflix_titles.csv"
REPORT_MD = REPO_ROOT / "docs" / "data-profile.md"

# Columns known to contain comma-separated multi-value strings. Profiling
# these separately drives the N:N bridge-table design decisions later.
MULTIVALUE_COLS = ["country", "cast", "listed_in"]


def load() -> pd.DataFrame:
    # Read with default inference; we WANT to see what pandas guesses so the
    # report can flag mismatches (e.g., date_added arriving as object).
    return pd.read_csv(RAW_CSV)


def schema_block(df: pd.DataFrame) -> str:
    rows = ["| Column | Dtype | Non-null | Null | Null % | Unique |",
            "|---|---|---:|---:|---:|---:|"]
    total = len(df)
    for col in df.columns:
        nn = df[col].notna().sum()
        nl = total - nn
        pct = nl / total * 100
        uniq = df[col].nunique(dropna=True)
        rows.append(f"| `{col}` | {df[col].dtype} | {nn:,} | {nl:,} | {pct:.1f}% | {uniq:,} |")
    return "\n".join(rows)


def multivalue_block(df: pd.DataFrame) -> str:
    """Delimiter hygiene matters: if some rows use ',' and others ', ',
    a naive split leaks whitespace into the dim tables."""
    out = []
    for col in MULTIVALUE_COLS:
        out.append(f"\n### `{col}`\n")
        non_null = df[col].dropna().astype(str)

        # Count rows that contain any comma (i.e., are actually multi-value).
        has_comma = non_null.str.contains(",").sum()

        # Sniff delimiter patterns: how many use ", " vs "," with no space vs mixed.
        with_space = non_null.str.contains(", ").sum()
        no_space = non_null.str.contains(r",(?!\s)", regex=True).sum()

        # Explode to get the atomic value count (post-split), using the robust
        # "comma + optional whitespace" split so both patterns are handled.
        exploded = non_null.str.split(r",\s*", regex=True).explode().str.strip()
        exploded = exploded[exploded != ""]  # drop any empties from trailing commas
        uniq_atomic = exploded.nunique()
        total_atomic = len(exploded)

        # Top 5 most frequent atomic values — sanity check for weird tokens.
        top5 = exploded.value_counts().head(5).to_dict()

        out.append(f"- Rows containing `,`: **{has_comma:,}** / {len(non_null):,}")
        out.append(f"- Rows with `\", \"` (comma+space): **{with_space:,}**")
        out.append(f"- Rows with `\",\"` (no space after): **{no_space:,}**")
        out.append(f"- Atomic values (post-split): **{total_atomic:,}** total, **{uniq_atomic:,}** unique")
        out.append(f"- Top 5 atomic values: `{top5}`")
    return "\n".join(out)


def date_block(df: pd.DataFrame) -> str:
    # Netflix CSV stores date_added as human strings like "September 25, 2021".
    # We try to parse and report what fails — those rows become the "unknown
    # date_added" bucket in dim_date.
    s = df["date_added"].astype("string").str.strip()
    parsed = pd.to_datetime(s, errors="coerce", format="%B %d, %Y")
    n_total = len(s)
    n_null_before = s.isna().sum()
    n_parsed = parsed.notna().sum()
    n_failed = n_total - n_null_before - n_parsed
    dmin, dmax = parsed.min(), parsed.max()
    return (
        f"- Rows: **{n_total:,}**\n"
        f"- Already null: **{n_null_before:,}**\n"
        f"- Parsed OK with `%B %d, %Y`: **{n_parsed:,}**\n"
        f"- Parse failures (need fallback): **{n_failed:,}**\n"
        f"- Date range parsed: **{dmin.date() if pd.notna(dmin) else 'n/a'} \u2192 "
        f"{dmax.date() if pd.notna(dmax) else 'n/a'}**"
    )


def duration_block(df: pd.DataFrame) -> str:
    # duration is unit-mixed: "90 min" for Movie, "2 Seasons" for TV Show.
    # We split by type so the cleaning script can produce two typed columns.
    out = []
    for t, sub in df.groupby("type"):
        units = sub["duration"].dropna().str.extract(r"\d+\s+(\w+)")[0]
        unit_counts = units.value_counts().to_dict()
        nums = pd.to_numeric(sub["duration"].dropna().str.extract(r"(\d+)")[0], errors="coerce")
        out.append(
            f"- **{t}**: n={len(sub):,}, units seen={unit_counts}, "
            f"numeric range=[{nums.min():.0f}, {nums.max():.0f}], "
            f"median={nums.median():.0f}"
        )
    return "\n".join(out)


def rating_block(df: pd.DataFrame) -> str:
    counts = df["rating"].value_counts(dropna=False).to_dict()
    # Known Netflix quirk: some rows have duration values (e.g. "74 min")
    # mistakenly placed in the rating column. We flag those here.
    suspicious = {k: v for k, v in counts.items() if isinstance(k, str) and "min" in k.lower()}
    lines = [f"- Value counts: `{counts}`"]
    if suspicious:
        lines.append(f"- \u26a0\ufe0f **Data quality flag** \u2014 `rating` contains duration-looking values: `{suspicious}`")
    return "\n".join(lines)


def duplicates_block(df: pd.DataFrame) -> str:
    dups_showid = df["show_id"].duplicated().sum()
    dups_title = df["title"].duplicated().sum()
    return (
        f"- Duplicate `show_id`: **{dups_showid}** (must be 0 \u2014 it is the natural key)\n"
        f"- Duplicate `title` (titles can legitimately repeat across types/years): **{dups_title}**"
    )


def build_report(df: pd.DataFrame) -> str:
    return f"""# Netflix Titles \u2014 Data Profile

> Auto-generated by `notebooks/01_profiling.py`. Do not edit by hand.
> Dataset: `data/raw/netflix_titles.csv` \u2014 {len(df):,} rows, {df.shape[1]} columns.

## 1. Schema & null audit

{schema_block(df)}

## 2. Multi-value columns (drivers for N:N bridges)

{multivalue_block(df)}

## 3. `date_added` parseability

{date_block(df)}

## 4. `duration` \u2014 unit mix by `type`

{duration_block(df)}

## 5. `rating` \u2014 distribution & anomalies

{rating_block(df)}

## 6. Key integrity

{duplicates_block(df)}

## 7. What this implies for the star schema

- Columns with `,`-separated multi-values \u2192 one **dim** + one **bridge** each
  (`dim_country`+`bridge_title_country`, `dim_genre`+`bridge_title_genre`,
  `dim_cast`+`bridge_title_cast`, `dim_director`+`bridge_title_director`).
- `date_added` failures \u2192 add an **"Unknown"** member to `dim_date` so the
  fact table can still FK in every row without losing records.
- `duration` \u2192 split into `duration_value` (int) + `duration_unit` (str)
  on the fact table; do **not** put into a dim (it is a measure attribute).
- Any row where `rating` looks like `"XX min"` must be repaired \u2014 the real
  rating is missing and the duration was shifted into the wrong column.
"""


def main() -> None:
    df = load()
    REPORT_MD.parent.mkdir(parents=True, exist_ok=True)
    report = build_report(df)
    REPORT_MD.write_text(report, encoding="utf-8")
    # Also echo a compact version to stdout so the user sees it immediately.
    print(f"[ok] Wrote {REPORT_MD.relative_to(REPO_ROOT)}")
    print(f"[info] shape = {df.shape}")
    print(f"[info] null counts:\n{df.isna().sum().to_string()}")


if __name__ == "__main__":
    main()
