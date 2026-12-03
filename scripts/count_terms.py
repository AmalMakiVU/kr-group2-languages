"""Count the vocabulary in terms/terms.csv per file and draw one bar chart.

Usage (from the repo folder):
    python scripts/sync_terms.py      # first: refresh terms.csv from the ontology and rule files
    python scripts/count_terms.py     # then: counts per file + results/terms_counts.png

One bar per file, split by kind of term. Datalog predicates are counted only when they have
no OWL counterpart (Datalog-only); they sit with the module their rule file belongs to
(featuresDatalog.rls -> features.owl). kbDatalog.rls joins several modules, so its
predicates get their own bar. Rows marked "planned, not built" are listed, not counted.
"""
import csv
import re
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TERMS = REPO / "terms" / "terms.csv"
OUT = REPO / "results" / "terms_counts.png"

KINDS = ["class", "defined class", "object property", "data property", "individual", "Datalog predicate"]
COLOURS = ["#4e79a7", "#59a14f", "#f28e2b", "#b07aa1", "#9c755f", "#9c9c9c"]   # one per kind, readable on white
FILES = ["core.owl", "features.owl", "languages.owl", "language-data.owl", "writing.owl",
         "geography.owl", "geography-data.owl", "kbDatalog.rls"]
MODULE_TO_FILE = {
    "core": "core.owl", "features": "features.owl", "languages": "languages.owl",
    "languages (data)": "language-data.owl", "writing": "writing.owl", "geography": "geography.owl",
    "geography (data)": "geography-data.owl",
    "featuresDatalog": "features.owl", "languagesDatalog": "languages.owl",
    "writingDatalog": "writing.owl", "geographyDatalog": "geography.owl", "kbDatalog": "kbDatalog.rls",
}


def file_of(row):
    first = row["module"].split(",")[0].strip()          # 'featuresDatalog, kbDatalog' -> featuresDatalog
    return MODULE_TO_FILE.get(first, first or "?")


def main():
    rows = list(csv.DictReader(TERMS.open(encoding="utf-8")))
    not_built = sorted(r["term"] for r in rows if r["kind"] not in KINDS)

    table = defaultdict(Counter)                          # file -> kind -> count
    for r in rows:
        if r["kind"] not in KINDS:
            continue
        m = re.fullmatch(r"\((\d+) countries\)", r["term"])  # summary row for the generated countries
        table[file_of(r)][r["kind"]] += int(m.group(1)) if m else 1

    # ---- printed table ----
    w = 11
    print(f"{'file':<20}" + "".join(f"{k[:w]:>{w + 1}}" for k in KINDS) + f"{'total':>8}")
    for f in FILES:
        print(f"{f:<20}" + "".join(f"{table[f][k] or '':>{w + 1}}" for k in KINDS) + f"{sum(table[f].values()):>8}")
    tot = {k: sum(table[f][k] for f in FILES) for k in KINDS}
    print(f"{'total':<20}" + "".join(f"{tot[k]:>{w + 1}}" for k in KINDS) + f"{sum(tot.values()):>8}")
    countries = table["geography-data.owl"]["individual"]
    owl_names = sum(tot[k] for k in KINDS if k != "Datalog predicate") - countries
    print()
    print(f"OWL names without the generated countries: {owl_names} "
          f"(complex definitions, i.e. defined classes: {tot['defined class']})")
    print(f"Country individuals generated from CLDR 49: {countries}")
    print(f"Datalog-only predicates: {tot['Datalog predicate']}")
    print(f"Planned, not built ({len(not_built)}): {', '.join(not_built)}")

    # ---- chart: one bar per file, split by kind ----
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    cap = max(sum(table[f].values()) for f in FILES if f != "geography-data.owl") + 12   # countries bar is cut here
    fig, ax = plt.subplots(figsize=(7.8, 4.0), facecolor="white")
    left = [0] * len(FILES)
    for k, colour in zip(KINDS, COLOURS):
        vals = [min(table[f][k], cap) for f in FILES]
        ax.barh(FILES, vals, left=left, color=colour, label=k, edgecolor="white", linewidth=0.8)
        left = [a + b for a, b in zip(left, vals)]
    for y, f in enumerate(FILES):
        total = sum(table[f].values())
        label = f"{total} (cut)" if total > cap else str(total)
        ax.text(min(total, cap) + 0.8, y, label, va="center", fontsize=9)
    ax.set_xlim(0, cap + 14)
    ax.invert_yaxis()
    ax.set_xlabel("number of terms")
    ax.set_title("Vocabulary per file (Datalog-only predicates with their module)", fontsize=10)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(fontsize=8, frameon=False, loc="lower right")
    fig.tight_layout()
    fig.savefig(OUT, dpi=200)
    print(f"\nChart: {OUT.relative_to(REPO)}")


if __name__ == "__main__":
    main()
