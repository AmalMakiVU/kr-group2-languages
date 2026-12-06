"""Generate the OWL data for languages, genealogy and typology features.

Sources (the same ones the Datalog side uses, so both KBs share one data set):
  data/typology_values.csv     feature values per language (scripts/build_typology.py; WALS 2020.6, PHOIBLE 2.0)
  lp/languagesDatalog.rls      genealogy facts (attestedLanguage, protoLanguage, languageFamily,
                               subgroupOf, memberOfFamily, hasParentLanguage; Glottolog 5.4)

Output (generated: re-run this script instead of editing them)
  ontology/language-data.owl   language and family individuals, genealogy links, feature values
  ontology/closure-data.owl    closure axioms "hasWordOrder only {...}" per language with a recorded
                               word order (imports kb.owl; load it to run the KB WITH closure, Q8)
  ontology/kb.owl              top file: imports languages.owl + geography-data.owl + language-data.owl

Names are resolved against the existing modules: a name already declared in an ontology
(e.g. features#SOV, core#Germanic) keeps that IRI; new languages/families go to languages#.
Usage: python scripts/build_language_data.py
"""
import csv, re, collections, pathlib
import rdflib
from rdflib import RDF, OWL, URIRef, BNode
from rdflib.collection import Collection

REPO = pathlib.Path(__file__).resolve().parent.parent
ONT = REPO / 'ontology'
B = 'http://www.semanticweb.org/group2/languages/'
CORE, LANGS = B + 'core#', B + 'languages#'

def known_names():
    """local name -> IRI for every entity declared in the schema modules."""
    names = {}
    for f in ['core.owl', 'features.owl', 'languages.owl', 'writing.owl', 'geography.owl']:
        g = rdflib.Graph(); g.parse(ONT / f, format='xml')
        for s, _, o in g.triples((None, RDF.type, None)):
            if isinstance(s, URIRef) and str(s).startswith(B) and o in (
                    OWL.Class, OWL.ObjectProperty, OWL.NamedIndividual, OWL.DatatypeProperty):
                names.setdefault(str(s).split('#')[-1], URIRef(s))
    return names

def read_facts(path):
    facts = collections.defaultdict(list)
    for line in open(path, encoding='utf-8'):
        line = line.split('%')[0].strip()
        m = re.fullmatch(r'(\w+)\(([^?)]*)\)\s*\.', line)      # ground facts only (no variables)
        if m:
            facts[m.group(1)].append(tuple(a.strip() for a in m.group(2).split(',')))
    return facts

def new_graph(iri, imports):
    g = rdflib.Graph()
    g.bind('core', CORE); g.bind('languages', LANGS); g.bind('owl', OWL)
    o = URIRef(iri); g.add((o, RDF.type, OWL.Ontology))
    for i in imports: g.add((o, OWL.imports, URIRef(i)))
    return g

def main():
    N = known_names()
    def iri(name, default_ns=LANGS):
        return N.get(name, URIRef(default_ns + name))
    def prop(name):
        if name not in N: raise SystemExit(f'property {name} not declared in any module')
        return N[name]

    g = new_graph(B + 'language-data', [B + 'languages'])
    def ind(name, cls):
        x = iri(name); g.add((x, RDF.type, OWL.NamedIndividual)); g.add((x, RDF.type, N[cls])); return x

    # genealogy (from lp/languagesDatalog.rls)
    F = read_facts(REPO / 'lp' / 'languagesDatalog.rls')
    for (l,) in F['attestedLanguage']: ind(l, 'AttestedLanguage')
    for (l,) in F['protoLanguage']: ind(l, 'ProtoLanguage')
    for (f,) in F['languageFamily']: ind(f, 'LanguageFamily')
    for a, b in F['subgroupOf']: g.add((iri(a), prop('subgroupOf'), iri(b)))
    for l, f in F['memberOfFamily']: g.add((iri(l), prop('memberOfFamily'), iri(f)))
    for l, p in F['hasParentLanguage']: g.add((iri(l), prop('hasParentLanguage'), iri(p)))

    # typology values (from data/typology_values.csv)
    rows = list(csv.DictReader(open(REPO / 'data' / 'typology_values.csv', encoding='utf-8')))
    orders = collections.defaultdict(list)
    # Source of each value as an OWL 2 axiom annotation (D18): HermiT ignores annotations,
    # so the provenance is kept without changing what the reasoner infers
    DCT = rdflib.Namespace('http://purl.org/dc/terms/')
    g.bind('dcterms', DCT)
    g.add((DCT.source, RDF.type, OWL.AnnotationProperty))
    for r in rows:
        s, p, o = iri(r['language']), prop(r['property']), N[r['value']]
        g.add((s, p, o))
        ax = BNode()
        g.add((ax, RDF.type, OWL.Axiom))
        g.add((ax, OWL.annotatedSource, s))
        g.add((ax, OWL.annotatedProperty, p))
        g.add((ax, OWL.annotatedTarget, o))
        g.add((ax, DCT.source, rdflib.Literal(r['source'])))
        if r['note']:
            g.add((ax, rdflib.RDFS.comment, rdflib.Literal(r['note'])))
        if r['property'] == 'hasWordOrder': orders[r['language']].append(r['value'])

    # every family/language individual declared different (no unique name assumption in OWL)
    for cls in ['AttestedLanguage', 'LanguageFamily']:
        members = sorted({s for s in g.subjects(RDF.type, N[cls])})
        node = BNode(); g.add((node, RDF.type, OWL.AllDifferent))
        lst = BNode(); Collection(g, lst, members); g.add((node, OWL.distinctMembers, lst))
    g.serialize(ONT / 'language-data.owl', format='xml', base=B + 'language-data')

    # top file
    k = new_graph(B + 'kb', [B + 'languages', B + 'geography-data', B + 'language-data'])
    k.serialize(ONT / 'kb.owl', format='xml', base=B + 'kb')

    # closure axioms: "the recorded word orders are the only ones" (used for Q8)
    c = new_graph(B + 'closure-data', [B + 'kb'])
    for lang, os_ in orders.items():
        r = BNode(); c.add((r, RDF.type, OWL.Restriction)); c.add((r, OWL.onProperty, prop('hasWordOrder')))
        one = BNode(); c.add((one, RDF.type, OWL.Class)); lst = BNode()
        Collection(c, lst, [N[o] for o in os_]); c.add((one, OWL.oneOf, lst))
        c.add((r, OWL.allValuesFrom, one)); c.add((iri(lang), RDF.type, r))
    c.serialize(ONT / 'closure-data.owl', format='xml', base=B + 'closure-data')
    print(f'language-data.owl: {len(g)} triples; closure-data.owl: {len(orders)} closure axioms; kb.owl written')

if __name__ == '__main__':
    main()
