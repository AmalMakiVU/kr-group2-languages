"""Check the geography OWL module with HermiT.

Usage (from any folder):
    python scripts/check_geography.py            # checks the module, then prints the answers on the real data

Loads ontology/geography-data.owl if it exists (it imports geography.owl -> core + features),
otherwise ontology/geography.owl alone. Test individuals are added in memory only;
the files on disk are never changed.

Checks
    1  consistent: HermiT finds no contradiction and no unsatisfiable class
    2  Q5: a language official in two countries declared different -> MultiCountryLanguage
    3  Q5, open world: same facts WITHOUT AllDifferent -> NOT inferred (no unique name assumption)
    4  Q10: a country with an SVO and an SOV official language -> MixedOrderCountry
    5  Q10, open world: a country with only an SVO language -> NOT inferred
"""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
from check_core import CheckError, find, load, preflight, reason  # noqa: E402  (same helpers as check_core)

ONTO_DIR = REPO / "ontology"


def owl_file() -> Path:
    data = ONTO_DIR / "geography-data.owl"
    return data if data.exists() else ONTO_DIR / "geography.owl"


def word_order(world, name):
    ind = world.search_one(iri=f"*features#{name}")
    if ind is None:
        raise CheckError(f"features#{name} not found (has features.owl changed its word-order individuals?)")
    return ind


# ---------- check 1 ----------

def check_consistent(path):
    import owlready2 as owl

    world, _ = load(path)
    try:
        reason(world)
    except owl.OwlReadyInconsistentOntologyError:
        return False, "ontology is inconsistent"
    empty = [c.name for c in world.inconsistent_classes() if c is not owl.Nothing]
    if empty:
        return False, "unsatisfiable classes: " + ", ".join(empty)
    return True, "consistent, no unsatisfiable classes"


# ---------- checks 2 and 3: Q5 ----------

def q5_world(path, all_different: bool):
    """One test language official in two test countries; True if MultiCountryLanguage is inferred."""
    import owlready2 as owl

    world, onto = load(path)
    language, country = find(world, "Language"), find(world, "Country")
    official = find(world, "officialLanguageIn")
    with onto:
        lang = language("TestSwahili")
        kenya, tanzania = country("TestKenya"), country("TestTanzania")
        setattr(lang, official.python_name, [kenya, tanzania])
        if all_different:
            owl.AllDifferent([kenya, tanzania])
    reason(world)
    return find(world, "MultiCountryLanguage") in lang.is_a


def check_q5_una(path):
    if q5_world(path, all_different=True):
        return True, "two different countries -> MultiCountryLanguage inferred"
    return False, "MultiCountryLanguage not inferred (cardinality restriction wrong?)"


def check_q5_open_world(path):
    if not q5_world(path, all_different=False):
        return True, "without AllDifferent the two countries may be one: correctly NOT inferred"
    return False, "inferred without AllDifferent (unexpected: OWL has no unique name assumption)"


# ---------- checks 4 and 5: Q10 ----------

def q10_world(path, orders):
    """One test country with one official test language per word order; True if MixedOrderCountry is inferred."""
    world, onto = load(path)
    language, country = find(world, "Language"), find(world, "Country")
    official, has_order = find(world, "officialLanguageIn"), find(world, "hasWordOrder")
    with onto:
        state = country("TestCountry")
        for i, order in enumerate(orders):
            lang = language(f"TestLanguage{i}")
            setattr(lang, has_order.python_name, [word_order(world, order)])
            setattr(lang, official.python_name, [state])
    reason(world)
    return find(world, "MixedOrderCountry") in state.is_a


def check_q10(path):
    if q10_world(path, ["SVO", "SOV"]):
        return True, "SVO + SOV official languages -> MixedOrderCountry inferred"
    return False, "MixedOrderCountry not inferred (inverse role or features import missing?)"


def check_q10_open_world(path):
    if not q10_world(path, ["SVO"]):
        return True, "only an SVO language -> correctly NOT inferred"
    return False, "MixedOrderCountry inferred for a country with only a VO language"


CHECKS = [
    ("1 consistent", check_consistent),
    ("2 Q5 with AllDifferent", check_q5_una),
    ("3 Q5 open world", check_q5_open_world),
    ("4 Q10", check_q10),
    ("5 Q10 open world", check_q10_open_world),
]


# ---------- answers on the real data ----------

def show_answers(path):
    print("\nAnswers on the real data")
    if path.name != "geography-data.owl":
        print("  (no ontology/geography-data.owl yet: run scripts/build_geography.py first)")
        return
    world, _ = load(path)
    reason(world)
    for cls in ("MultiCountryLanguage", "MixedOrderCountry"):
        names = sorted(i.name for i in find(world, cls).instances())
        print(f"  {cls} ({len(names)}): {', '.join(names) or '-'}")
    print("  (MixedOrderCountry stays empty until the language individuals have hasWordOrder facts)")


def main() -> int:
    path = owl_file()
    print(f"Checking {path.relative_to(REPO)}\n")
    try:
        preflight(path)
    except CheckError as e:
        print(f"[ERROR] {e}")
        return 1
    passed = True
    for label, fn in CHECKS:
        try:
            ok, msg = fn(path)
        except CheckError as e:
            ok, msg = False, str(e)
        passed &= ok
        print(f"[{'PASS' if ok else 'FAIL'}] {label} - {msg}")
    try:
        show_answers(path)
    except CheckError as e:
        print(f"  [ERROR] {e}")
    print("\nAll checks pass." if passed else "\nSome checks failed - see FAIL lines above.")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
