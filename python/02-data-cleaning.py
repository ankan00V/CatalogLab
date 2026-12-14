"""
Cleaning + modeling for Netflix Titles dataset.

Produces three Parquet files in data/clean/:
  - titles.parquet          (1 row per title, 8.807 rows)
  - title_country.parquet   (N:N bridge, one row per title-country pair)
  - title_genre.parquet     (N:N bridge, one row per title-genre pair, with macro)

Cell markers (# %%) let this file open as a notebook in VSCode.
Run end-to-end: python notebooks/02_cleaning.py
"""

# %% [markdown]
# # Netflix Cleaning & Modeling
#
# Model: flat fact `titles` + two bridges (`title_country`, `title_genre`).
# Cast/director/rating stay denormalized on `titles` as strings/columns —
# none of the 7 target visuals filter by those dims, so a dim+bridge would
# be overhead with no payoff.

# %%
from __future__ import annotations

from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
RAW_CSV = REPO_ROOT / "data" / "raw" / "netflix_titles.csv"
CLEAN_DIR = REPO_ROOT / "data" / "clean"
CLEAN_DIR.mkdir(parents=True, exist_ok=True)

# %% [markdown]
# ## Step 1 — Load raw

# %%
df = pd.read_csv(RAW_CSV)
print(f"[load] shape = {df.shape}")
assert df["show_id"].is_unique, "show_id must be unique"

# %% [markdown]
# ## Step 2 — Repair the 3 poisoned `rating` rows
#
# Profiling flagged 3 rows where `rating` holds a duration string
# (`"74 min"`, `"84 min"`, `"66 min"`). On those rows `duration` is NaN.
# The real rating is lost — we shift the value to `duration` and set
# `rating = NaN` so downstream code treats it as a true missing rating.

# %%
poisoned = df["rating"].astype("string").str.match(r"^\d+\s+min$", na=False)
n_poisoned = poisoned.sum()
print(f"[repair] poisoned rating rows: {n_poisoned}")

# Move the duration-like string into `duration`; null out `rating`.
df.loc[poisoned, "duration"] = df.loc[poisoned, "rating"]
df.loc[poisoned, "rating"] = pd.NA

# Sanity: after repair, no rating should end with " min".
assert not df["rating"].astype("string").str.contains(r"\d+\s+min$", na=False, regex=True).any()

# %% [markdown]
# ## Step 3 — Parse `date_added` to real datetime

# %%
df["date_added"] = pd.to_datetime(
    df["date_added"].astype("string").str.strip(),
    format="%B %d, %Y",
    errors="coerce",
)
n_dates_null = df["date_added"].isna().sum()
print(f"[date] NaT count = {n_dates_null} (expected 10)")

# %% [markdown]
# ## Step 4 — Split `duration` into value + unit
#
# Movie → "90 min" → (90, "min"). TV Show → "2 Seasons" → (2, "Seasons").
# We normalise "Season" singular to "Seasons" so the unit set is stable.

# %%
dur = df["duration"].astype("string").str.extract(r"(?P<value>\d+)\s+(?P<unit>\w+)")
df["duration_value"] = pd.to_numeric(dur["value"], errors="coerce").astype("Int64")
df["duration_unit"] = dur["unit"].replace({"Season": "Seasons"})
print(f"[duration] unit counts:\n{df['duration_unit'].value_counts(dropna=False).to_string()}")

# %% [markdown]
# ## Step 5 — Derive `audience` from `rating`
#
# Bucketing keeps the beeswarm visual readable (4 colour classes vs 15).
# Mapping follows Netflix's own parental-guidance tiers.

# %%
AUDIENCE_MAP = {
    # Kids
    "TV-Y": "Kids", "TV-Y7": "Kids", "TV-Y7-FV": "Kids", "TV-G": "Kids", "G": "Kids",
    # Older Kids / Teens
    "PG": "Teens", "TV-PG": "Teens", "PG-13": "Teens", "TV-14": "Teens",
    # Adults
    "R": "Adults", "TV-MA": "Adults", "NC-17": "Adults",
    # Unrated / not rated — treat as Unknown so viz can grey them out
    "NR": "Unknown", "UR": "Unknown",
}
df["audience"] = df["rating"].map(AUDIENCE_MAP).fillna("Unknown")
print(f"[audience] counts:\n{df['audience'].value_counts().to_string()}")

# %% [markdown]
# ## Step 6 — Normalise multi-value columns
#
# Rename to `_list` suffix (clearer semantics) and rebuild each string
# with the `", "` canonical delimiter so downstream `.str.split(", ")`
# is safe. We also strip whitespace from each atomic token.

# %%
def normalise_multi(series: pd.Series) -> pd.Series:
    # Split on comma + optional whitespace; trim each piece; drop empties;
    # rejoin with a canonical ", " separator. Nulls stay null.
    return (
        series.astype("string")
        .str.split(r",\s*", regex=True)
        .apply(lambda lst: ", ".join(s.strip() for s in lst if s and s.strip()) if isinstance(lst, list) else pd.NA)
    )

df["country_list"] = normalise_multi(df["country"])
df["cast_list"] = normalise_multi(df["cast"])
df["genre_list"] = normalise_multi(df["listed_in"])
df["director_list"] = normalise_multi(df["director"])

# %% [markdown]
# ## Step 7 — Assemble the `titles` fact table

# %%
titles = df[[
    "show_id",
    "title",
    "type",
    "release_year",
    "date_added",
    "rating",
    "audience",
    "duration_value",
    "duration_unit",
    "country_list",
    "genre_list",
    "cast_list",
    "director_list",
    "description",
]].copy()

print(f"[titles] shape = {titles.shape}")
print(titles.dtypes.to_string())

# %% [markdown]
# ## Step 8 — Build `title_country` bridge

# %%
title_country = (
    titles[["show_id", "country_list"]]
    .dropna(subset=["country_list"])
    .assign(country=lambda d: d["country_list"].str.split(", "))
    .explode("country")
    .loc[:, ["show_id", "country"]]
    .reset_index(drop=True)
)
title_country["country"] = title_country["country"].str.strip()
title_country = title_country[title_country["country"] != ""]
print(f"[title_country] shape = {title_country.shape} (expected ~10.012)")

# %% [markdown]
# ## Step 9 — Build `title_genre` bridge with macro grouping
#
# The mapping below groups 42 raw Netflix categories into ~15 macros.
# This is a first pass; tweak freely. Any unmapped raw genre will raise
# at the validation step.

# %%
GENRE_MACRO_MAP = {
    # Drama
    "Dramas": "Drama", "TV Dramas": "Drama", "Independent Movies": "Drama",
    "Teen TV Shows": "Drama",
    # Comedy
    "Comedies": "Comedy", "TV Comedies": "Comedy",
    "Stand-Up Comedy": "Comedy", "Stand-Up Comedy & Talk Shows": "Comedy",
    # Action
    "Action & Adventure": "Action", "TV Action & Adventure": "Action",
    # Thriller / Horror
    "Thrillers": "Thriller & Horror", "TV Thrillers": "Thriller & Horror",
    "Horror Movies": "Thriller & Horror", "TV Horror": "Thriller & Horror",
    "TV Mysteries": "Thriller & Horror",
    # Sci-Fi & Fantasy
    "Sci-Fi & Fantasy": "Sci-Fi & Fantasy", "TV Sci-Fi & Fantasy": "Sci-Fi & Fantasy",
    # Romance
    "Romantic Movies": "Romance", "Romantic TV Shows": "Romance",
    # Documentary
    "Documentaries": "Documentary", "Docuseries": "Documentary",
    "Science & Nature TV": "Documentary",
    # Reality
    "Reality TV": "Reality",
    # Kids & Family
    "Kids' TV": "Kids & Family", "Children & Family Movies": "Kids & Family",
    # International (region-bucketed together so the treemap doesn't explode)
    "International Movies": "International", "International TV Shows": "International",
    "British TV Shows": "International", "Korean TV Shows": "International",
    "Spanish-Language TV Shows": "International",
    # Anime
    "Anime Features": "Anime", "Anime Series": "Anime",
    # Specialty / small buckets
    "Music & Musicals": "Music",
    "Faith & Spirituality": "Faith & Spirituality",
    "LGBTQ Movies": "LGBTQ",
    "Sports Movies": "Sports",
    "Classic Movies": "Classic & Cult", "Classic & Cult TV": "Classic & Cult",
    "Cult Movies": "Classic & Cult",
    "Crime TV Shows": "Crime",
    # Generic catch-alls Netflix uses — keep as their own macro so they're
    # visible; we can re-bucket after inspecting the data.
    "Movies": "Uncategorised", "TV Shows": "Uncategorised",
}

title_genre = (
    titles[["show_id", "genre_list"]]
    .dropna(subset=["genre_list"])
    .assign(genre=lambda d: d["genre_list"].str.split(", "))
    .explode("genre")
    .loc[:, ["show_id", "genre"]]
    .reset_index(drop=True)
)
title_genre["genre"] = title_genre["genre"].str.strip()
title_genre = title_genre[title_genre["genre"] != ""]
title_genre["genre_macro"] = title_genre["genre"].map(GENRE_MACRO_MAP)

unmapped = sorted(title_genre.loc[title_genre["genre_macro"].isna(), "genre"].unique())
if unmapped:
    raise ValueError(f"Unmapped genres — add to GENRE_MACRO_MAP: {unmapped}")

print(f"[title_genre] shape = {title_genre.shape} (expected ~19.323)")
print(f"[title_genre] macro counts:\n{title_genre['genre_macro'].value_counts().to_string()}")

# %% [markdown]
# ## Step 10 — Integrity validation
#
# Any failure here means a bug in earlier steps. Fix before writing Parquet.

# %%
def validate() -> None:
    # Fact table invariants
    assert len(titles) == 8807, f"titles row count drifted: {len(titles)}"
    assert titles["show_id"].is_unique, "show_id must remain unique in titles"
    # Bridge referential integrity — no orphans
    titles_ids = set(titles["show_id"])
    assert set(title_country["show_id"]).issubset(titles_ids), "title_country has orphan show_id"
    assert set(title_genre["show_id"]).issubset(titles_ids), "title_genre has orphan show_id"
    # Bridges must be uniquely keyed on (show_id, entity)
    assert not title_country.duplicated(["show_id", "country"]).any(), "dup in title_country"
    assert not title_genre.duplicated(["show_id", "genre"]).any(), "dup in title_genre"
    # Audience coverage = 100% (fillna Unknown guarantees this)
    assert titles["audience"].notna().all()
    # Every non-null date_added should be in a sane range
    d = titles["date_added"].dropna()
    assert d.min().year >= 2008 and d.max().year <= 2025
    print("[validate] all integrity checks passed")

validate()

# %% [markdown]
# ## Step 11 — Write Parquet

# %%
titles.to_parquet(CLEAN_DIR / "titles.parquet", index=False)
title_country.to_parquet(CLEAN_DIR / "title_country.parquet", index=False)
title_genre.to_parquet(CLEAN_DIR / "title_genre.parquet", index=False)
for p in sorted(CLEAN_DIR.glob("*.parquet")):
    size_kb = p.stat().st_size / 1024
    print(f"[write] {p.name:30s}  {size_kb:8.1f} KB")
