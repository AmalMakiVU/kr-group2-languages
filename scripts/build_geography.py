"""Turn the official-language export into the geography data for both knowledge bases (OWL and Datalog).

Source (decided 2 Dec): CLDR 49 territoryInfo, official + de_facto_official (scripts/build_cldr_export.py
writes data/cldr_geography.csv). The old Wikidata P37 export (data/wikidata_geography.csv) still works as input.

Usage (from any folder):
    python scripts/build_geography.py                       # reads data/cldr_geography.csv
    python scripts/build_geography.py path/to/export.csv    # reads another export

Input
    data/wikidata_geography.csv       CSV download of data/wikidata_geography.rq
    data/geography_language_map.csv   Wikidata language item -> KB language (merges live here)

Output (all generated: re-run this script instead of editing them)
    ontology/geography-data.owl       country individuals + officialLanguageIn facts + AllDifferent
    lp/geographyDatalog.rls           the same facts for Nemo, followed by the geography rules (RULES below)
    data/geography_quality_report.md  what was merged, dropped or suspicious (for the report)
"""
import csv
import re
import sys
import unicodedata
from collections import defaultdict
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
EXPORT = REPO / "data" / "cldr_geography.csv"
LANG_MAP = REPO / "data" / "geography_language_map.csv"
OUT_OWL = REPO / "ontology" / "geography-data.owl"
OUT_REPORT = REPO / "data" / "geography_quality_report.md"
OUT_LP = REPO / "lp" / "geographyDatalog.rls"

BASE = "http://www.semanticweb.org/group2/languages"
CORE, LANGS, GEO = f"{BASE}/core#", f"{BASE}/languages#", f"{BASE}/geography#"
WD = "http://www.wikidata.org/entity/"
SOURCE = "CLDR 49 (territoryInfo, official + de_facto_official)"   # set in main() from the export name


# ---------- names ----------

def camel(label: str) -> str:
    """'People's Republic of China' -> 'PeoplesRepublicOfChina', 'São Tomé' -> 'SaoTome'."""
    ascii_text = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode()
    ascii_text = ascii_text.replace("'", "").replace("’", "")
    words = re.findall(r"[A-Za-z0-9]+", ascii_text)
    return "".join(w[0].upper() + w[1:] for w in words)


def qid(uri: str) -> str:
    return uri.strip().rsplit("/", 1)[-1]


# ---------- read ----------

def read_language_map(path: Path):
    with path.open(newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["wikidata_qid"].strip()]
    return {r["wikidata_qid"].strip(): r for r in rows}


def read_export(path: Path):
    if not path.exists():
        sys.exit(f"Not found: {path}\nRun data/wikidata_geography.rq at https://query.wikidata.org, "
                 "download the result as CSV and save it under that name.")
    with path.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    need = {"country", "countryLabel", "lang", "langLabel"}
    if not rows or not need <= set(rows[0]):
        sys.exit(f"{path.name} does not look like the query's CSV export (need columns {sorted(need)}).")
    return rows


# ---------- clean ----------

def clean(rows, lang_map):
    """Map Wikidata rows to (kb_language, country) facts and log every data-quality decision."""
    log = defaultdict(list)
    countries = {}                     # country QID -> dict(name, label, iso2)
    facts = defaultdict(set)           # (kb_language, country QID) -> Wikidata language labels behind it
    seen_lang_qids = set()

    for r in rows:
        lq, cq = qid(r["lang"]), qid(r["country"])
        seen_lang_qids.add(lq)
        entry = lang_map.get(lq)
        if entry is None:
            log["dropped: language not in the map"].append(f"{r['langLabel']} ({lq}) in {r['countryLabel']}")
            continue
        if r["langLabel"].strip() != entry["wikidata_label"].strip():
            log["check: Wikidata label differs from the map (wrong QID?)"].append(
                f"{lq}: map says '{entry['wikidata_label']}', Wikidata says '{r['langLabel']}'")
        if re.fullmatch(r"Q\d+", r["countryLabel"].strip()):
            log["check: country has no English label"].append(cq)
        countries.setdefault(cq, {"label": r["countryLabel"].strip(), "iso2": r.get("iso2", "").strip()})
        facts[(entry["kb_language"].strip(), cq)].add(r["langLabel"].strip())

    # several Wikidata items for one KB language in one country -> one fact (e.g. Serbian + Bosnian in Bosnia)
    for (lang, cq), labels in sorted(facts.items()):
        if len(labels) > 1:
            log["merged: several Wikidata items became one fact"].append(
                f"{lang} in {countries[cq]['label']}: {', '.join(sorted(labels))}")

    # one name per country, unique (two QIDs with the same label would silently become one individual)
    names = {}
    for cq, c in countries.items():
        name = camel(c["label"]) or cq
        if name in names.values():
            log["check: two countries share a name, QID appended"].append(f"{c['label']} ({cq})")
            name = f"{name}_{cq}"
        names[cq] = name
        c["name"] = name

    unused = sorted(set(lang_map) - seen_lang_qids)
    if unused:
        log["info: map entries with no official-language statement"].extend(
            f"{lang_map[q]['wikidata_label']} ({q})" for q in unused)

    kb_languages = sorted({r["kb_language"].strip() for r in lang_map.values()})
    official = sorted((lang, countries[cq]["name"]) for (lang, cq) in facts)
    return kb_languages, countries, official, log


# ---------- write ----------

def write_owl(countries, official, path: Path):
    from rdflib import Graph, Literal, Namespace, URIRef
    from rdflib.collection import Collection
    from rdflib.namespace import OWL, RDF, RDFS

    core, langs, geo = Namespace(CORE), Namespace(LANGS), Namespace(GEO)
    g = Graph()
    for prefix, ns in (("core", core), ("languages", langs), ("geography", geo), ("owl", OWL)):
        g.bind(prefix, ns)

    onto = URIRef(f"{BASE}/geography-data")
    g.add((onto, RDF.type, OWL.Ontology))
    g.add((onto, OWL.imports, URIRef(f"{BASE}/geography")))
    g.add((onto, RDFS.comment, Literal(
        f"GENERATED by scripts/build_geography.py on {date.today()} from {SOURCE}. Do not edit by hand.")))

    country_nodes = []
    for cq, c in sorted(countries.items(), key=lambda kv: kv[1]["name"]):
        node = geo[c["name"]]
        country_nodes.append(node)
        g.add((node, RDF.type, OWL.NamedIndividual))
        g.add((node, RDF.type, core.Country))
        g.add((node, RDFS.label, Literal(c["label"], lang="en")))
        if cq.startswith("Q"):
            g.add((node, RDFS.seeAlso, URIRef(WD + cq)))
        if c.get("iso2"):
            g.add((node, RDFS.comment, Literal(f"ISO 3166 / CLDR territory code {c['iso2']}")))

    for lang, country in official:
        g.add((langs[lang], RDF.type, OWL.NamedIndividual))
        g.add((langs[lang], geo.officialLanguageIn, geo[country]))

    # OWL has no unique name assumption, so clarify that all individuals are different: without this, ">= 2 countries" (Q5) is never inferred
    if len(country_nodes) > 1:
        from rdflib import BNode
        all_diff, members = BNode(), BNode()
        g.add((all_diff, RDF.type, OWL.AllDifferent))
        g.add((all_diff, OWL.distinctMembers, members))
        Collection(g, members, country_nodes)

    g.serialize(path, format="xml", base=str(onto))


RULES = r"""
%% ================= Rules (geography module) =================
%% Needs the other modules when run for the CQs:
%%   attestedLanguage from languagesDatalog.rls, voLanguage / ovLanguage / noDominantOrderLanguage
%%   from featuresDatalog.rls; writingDatalog.rls uses multiCountryLanguage for the combined Q5.

%% ---------- Inverse role (OWL: owl:inverseOf) ----------
hasOfficialLanguage(?C, ?L) :- officialLanguageIn(?L, ?C) .

%% ---------- Typing (OWL: range of officialLanguageIn) ----------
country(?C) :- hasOfficialLanguage(?C, _) .

%% ---------- Q5 (country half): official in at least two different countries ----------
%% OWL: MultiCountryLanguage needs AllDifferent; Datalog has the unique name assumption
multiCountryLanguage(?L) :- officialLanguageIn(?L, ?C1), officialLanguageIn(?L, ?C2), ?C1 != ?C2 .

%% ---------- Closed world: languages official in no country (OWL cannot conclude this) ----------
hasOfficialCountry(?L) :- officialLanguageIn(?L, ?C) .
noOfficialCountry(?L) :- attestedLanguage(?L), ~hasOfficialCountry(?L) .

%% ---------- Q10: countries with a VO and an OV official language ----------
%% Same reading as the OWL class MixedOrderCountry (a no-dominant language counts as both)
mixedOrderCountry(?C) :- hasOfficialLanguage(?C, ?L1), voLanguage(?L1),
                         hasOfficialLanguage(?C, ?L2), ovLanguage(?L2) .

%% Strict reading (not expressible in OWL: needs negation as failure)
mixedOrderCountryStrict(?C) :- hasOfficialLanguage(?C, ?L1), voLanguage(?L1), ~noDominantOrderLanguage(?L1),
                               hasOfficialLanguage(?C, ?L2), ovLanguage(?L2), ~noDominantOrderLanguage(?L2) .

%% ---------- Data check: official language not in the sample (should derive nothing) ----------
unknownOfficialLanguage(?L) :- officialLanguageIn(?L, _), ~attestedLanguage(?L) .
"""


def write_lp(countries, official, path: Path):
    """Nemo program: one officialLanguageIn fact per OWL fact (same names), then RULES."""
    qid_of = {c["name"]: cq for cq, c in countries.items()}
    lines = [
        "%% geographyDatalog.rls : geography module (Datalog, Nemo)",
        f"%% GENERATED by scripts/build_geography.py from {SOURCE} - do not edit the facts by hand",
        f"%% Same names as geography-data.owl. officialLanguageIn(Language, Country): {SOURCE}.",
        "",
        "%% ================= Facts =================",
    ]
    lines += [f"officialLanguageIn({lang}, {country}) .   %% {qid_of[country]}"
              for lang, country in official]
    path.write_text("\n".join(lines) + "\n" + RULES, encoding="utf-8")


def write_report(export: Path, rows, kb_languages, countries, official, log, path: Path):
    per_lang = defaultdict(list)
    for lang, country in official:
        per_lang[lang].append(country)
    out = [
        "# Geography data: quality report",
        "",
        f"Generated by `scripts/build_geography.py` on {date.today()} from `{export.name}`.",
        "",
        f"- Source: {SOURCE}",
        f"- Rows read: {len(rows)}",
        f"- Countries kept: {len(countries)}",
        f"- officialLanguageIn facts: {len(official)}",
        "",
        "## Countries per KB language",
        "",
        "| Language | # | Countries |",
        "|---|---|---|",
    ]
    for lang in kb_languages:
        cs = per_lang.get(lang, [])
        out.append(f"| {lang} | {len(cs)} | {', '.join(cs) or '(none in the source)'} |")
    for section, items in sorted(log.items()):
        out += ["", f"## {section[0].upper()}{section[1:]}", ""] + [f"- {i}" for i in items]
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def main(argv):
    global SOURCE
    export = Path(argv[0]).resolve() if argv else EXPORT
    if "wikidata" in export.name:
        SOURCE = "Wikidata P37"
    rows = read_export(export)
    kb_languages, countries, official, log = clean(rows, read_language_map(LANG_MAP))
    write_owl(countries, official, OUT_OWL)
    write_lp(countries, official, OUT_LP)
    write_report(export, rows, kb_languages, countries, official, log, OUT_REPORT)
    print(f"{len(rows)} rows -> {len(countries)} countries, {len(official)} officialLanguageIn facts")
    for section, items in sorted(log.items()):
        print(f"  {section}: {len(items)}")
    print(f"Wrote {OUT_OWL.relative_to(REPO)}, {OUT_LP.relative_to(REPO)}, {OUT_REPORT.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
