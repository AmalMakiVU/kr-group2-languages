"""Turn CLDR 49 territory data into the geography export read by build_geography.py.

Usage (from any folder):
    python scripts/build_cldr_export.py --supplemental PATH/supplementalData.xml --names PATH/en.xml

Get the two files from the CLDR 49 release (tag release-49 of github.com/unicode-org/cldr):
    common/supplemental/supplementalData.xml   territoryInfo: languages per territory with officialStatus
    common/main/en.xml                         English territory names

Rule (decided 2 Dec, one source for official languages):
    keep officialStatus = official or de_facto_official; drop official_regional.
    Every CLDR territory counts as a Country (e.g. Taiwan, Puerto Rico).
    Script variants (sr_Latn, zh_Hant) count as the base language.

Output
    data/cldr_geography.csv   columns country, countryLabel, iso2, lang, langLabel, officialStatus
                              (lang = Wikidata item of the KB language, via data/geography_language_map.csv,
                               so build_geography.py reads it like the old Wikidata export)
"""
import argparse
import csv
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LANG_MAP = REPO / "data" / "geography_language_map.csv"
OUT = REPO / "data" / "cldr_geography.csv"
WD = "http://www.wikidata.org/entity/"
KEEP = {"official", "de_facto_official"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--supplemental", required=True, type=Path)
    ap.add_argument("--names", required=True, type=Path)
    a = ap.parse_args()

    with LANG_MAP.open(newline="", encoding="utf-8") as f:
        code_to = {}
        for r in csv.DictReader(f):
            code = (r.get("cldr_code") or "").strip()
            if code:
                code_to[code] = (r["wikidata_qid"].strip(), r["wikidata_label"].strip())

    names = {}
    for t in ET.parse(a.names).getroot().iter("territory"):
        if t.get("alt") is None:
            names[t.get("type")] = t.text

    rows, dropped = [], []
    for terr in ET.parse(a.supplemental).getroot().iter("territory"):
        iso2 = terr.get("type")
        for lp in terr.findall("languagePopulation"):
            base, status = lp.get("type").split("_")[0], lp.get("officialStatus")
            if base not in code_to or not status:
                continue
            if status not in KEEP:
                dropped.append(f"{lp.get('type')} in {names.get(iso2, iso2)} ({status})")
                continue
            q, label = code_to[base]
            rows.append({"country": f"cldr:{iso2}", "countryLabel": names.get(iso2, iso2), "iso2": iso2,
                         "lang": WD + q, "langLabel": label, "officialStatus": status})

    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} rows -> {OUT.relative_to(REPO)}")
    print(f"dropped (official_regional): {len(dropped)}")
    for d in dropped:
        print("  ", d)


if __name__ == "__main__":
    main()
