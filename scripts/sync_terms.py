"""Bring terms/terms.csv in line with what is actually built (OWL modules + generated data + lp/*.rls).

Keeps the hand-written columns (definition, source, added_by, notes, definition_source) and recomputes:
  kind       class | defined class | object property | data property | individual | Datalog predicate
  module     where it is declared (core, features, languages, writing, geography, language-data, lp file)
  class_group  parent class (classes), type (individuals), domain -> range (properties)
  in_owl / in_lp  yes / no, from the files
Terms in the CSV that exist nowhere are kept and flagged in notes ("not built").
Countries (generated from CLDR 49) are summarised in one row, not listed.
Reads the old file in any of utf-8 / mac_roman / latin-1; writes UTF-8.
Usage: python scripts/sync_terms.py
"""
import csv, re, pathlib, collections
import rdflib
from rdflib import RDF, RDFS, OWL, URIRef

REPO = pathlib.Path(__file__).resolve().parent.parent
B = 'http://www.semanticweb.org/group2/languages/'
CSV = REPO / 'terms' / 'terms.csv'
COLS = ['term', 'kind', 'module', 'class_group', 'definition', 'source', 'in_owl', 'in_lp', 'added_by', 'notes', 'definition_source', 'plan_group']
def n(x): return str(x).split('#')[-1]
def lower_first(name):          # VOLanguage -> voLanguage, Q3Counterexample -> q3Counterexample, MarkedConsonant -> markedConsonant
    m = re.match(r'([A-Z]+)(?=[A-Z][a-z])|([A-Z][0-9]*)', name)
    k = len(m.group(0)) if m else 1
    return name[:k].lower() + name[k:]

def read_old():
    raw = CSV.read_bytes()
    for enc in ('utf-8', 'mac_roman', 'latin-1'):
        try: txt = raw.decode(enc); break
        except UnicodeDecodeError: pass
    rows = list(csv.DictReader(txt.splitlines()))
    out = {}
    for r in rows:
        t = (r.get('term') or '').strip()
        if not t: continue
        out[t] = dict(definition=(r.get('definition') or '').strip(), source=(r.get('source') or '').strip(),
                      added_by=(r.get('added_by') or '').strip(), notes=(r.get('notes') or '').strip(),
                      definition_source=(r.get('definition_source') or r.get('definition shource') or '').strip(),
                      plan_group=(r.get('plan_group') or r.get('Kind according to plan') or '').strip())
    return out

def owl_terms():
    T = {}
    files = ['core', 'features', 'languages', 'writing', 'geography', 'language-data']
    gs = {f: rdflib.Graph().parse(REPO / 'ontology' / f'{f}.owl', format='xml') for f in files}
    allg = rdflib.Graph()
    for g in gs.values(): allg += g
    defined = {n(c) for c in allg.subjects(OWL.equivalentClass, None) if isinstance(c, URIRef)}
    for f, g in gs.items():
        for kind_uri, kind in [(OWL.Class, 'class'), (OWL.ObjectProperty, 'object property'), (OWL.DatatypeProperty, 'data property'), (OWL.NamedIndividual, 'individual')]:
            for s in g.subjects(RDF.type, kind_uri):
                if not (isinstance(s, URIRef) and str(s).startswith(B)): continue
                name = n(s)
                if name in T: continue
                k = 'defined class' if kind == 'class' and name in defined else kind
                if kind == 'class':
                    grp = ', '.join(sorted(n(p) for p in allg.objects(s, RDFS.subClassOf) if isinstance(p, URIRef)))
                elif kind == 'individual':
                    grp = ', '.join(sorted(n(t) for t in allg.objects(s, RDF.type) if t != OWL.NamedIndividual and isinstance(t, URIRef)))
                else:
                    d, r = allg.value(s, RDFS.domain), allg.value(s, RDFS.range)
                    flags = [n(t).replace('Property', '').lower() for t in allg.objects(s, RDF.type) if n(t) in ('FunctionalProperty', 'TransitiveProperty')]
                    sup = [n(p) for p in allg.objects(s, RDFS.subPropertyOf) if str(p).startswith(B)]
                    inv = [n(p) for p in allg.objects(s, OWL.inverseOf)]
                    grp = (f'{n(d) if d else "?"} → {n(r) if r else "?"}' + (f'; ⊑ {", ".join(sup)}' if sup else '')
                           + (f'; inverse of {inv[0]}' if inv else '') + (f'; {", ".join(flags)}' if flags else ''))
                home = str(s)[len(B):].split('#')[0]
                T[name] = dict(kind=k, module=home if f != 'language-data' else f'{home} (data)', class_group=grp)
    return T

def lp_terms():
    preds, consts = collections.defaultdict(set), set()
    for p in sorted((REPO / 'lp').glob('*.rls')):
        txt = re.sub(r'%[^\n]*', '', p.read_text(encoding='utf-8'))
        for m in re.finditer(r'\b([a-z]\w*)\s*\(', txt): preds[m.group(1)].add(p.stem)
        for args in re.findall(r'\(([^()]*)\)', txt):
            for a in args.split(','):
                a = a.strip()
                if re.fullmatch(r'[A-Z]\w*', a): consts.add(a)
    return preds, consts

# old names in the plan -> name as built (their definition/notes are carried over)
RENAMED = {'Afro-Asiatic': 'AfroAsiatic', 'Arabic': 'StandardArabic', 'Atlantic-Congo': 'AtlanticCongo', 'Indo-Iranian': 'IndoIranian',
           'Sino-Tibetan': 'SinoTibetan', 'Serbian-Croatian-Bosnian': 'SerbianCroatianBosnian', 'Ge’ez': 'Geez', "Ge'ez": 'Geez',
           'MixedMorphFamily': 'MixedMorphologyFamily', 'ViolatesUniversal4': 'Universal4Violator', 'NoDominantOrder': 'NoDominantOrderLanguage',
           'VOOrder': 'voOrder', 'OVOrder': 'ovOrder', 'Preposition': 'Prepositions', 'Postposition': 'Postpositions',
           'Isolating': 'IsolatingLanguage', 'Concatenative': 'ConcatenativeLanguage', 'CyrillicAlphabet': 'Cyrillic',
           'LatinAlphabet': 'LatinScript', 'LexicalTone': 'ToneSystem', 'SOVLanguage': 'OVLanguage'}
COUNTRIES = {'Austria', 'Bosnia', 'China', 'Germany', 'India', 'Iran', 'Japan', 'Kenya', 'Nigeria', 'Serbia', 'South Africa', 'Taiwan', 'Tanzania'}

def main():
    old, O = read_old(), owl_terms()
    for a, b in RENAMED.items():
        if a in old:
            h = old.pop(a); t = old.setdefault(b, dict(definition='', source='', added_by='', notes='', definition_source='', plan_group=''))
            for k in ('definition', 'source', 'definition_source', 'plan_group', 'added_by'):
                t[k] = t.get(k) or h.get(k, '')
            t['notes'] = '; '.join(x for x in [t.get('notes', ''), f'formerly {a}'] if x)
    for c in COUNTRIES: old.pop(c, None)
    P, C = lp_terms()
    rows, seen = [], set()
    for name, o in O.items():
        if o['module'].startswith('geography') and o['kind'] == 'individual': continue
        h = old.get(name, {})
        lp_name = lower_first(name) if o['kind'] != 'individual' else name
        in_lp = (lp_name in P or name in P) if o['kind'] != 'individual' else name in C
        rows.append(dict(term=name, **o, in_owl='yes', in_lp='yes' if in_lp else 'no',
                         **{k: h.get(k, '') for k in ['definition', 'source', 'notes', 'definition_source', 'plan_group']},
                         added_by=h.get('added_by') or 'generated 30 Nov'))
        seen |= {name, lp_name}
    for pred, files in sorted(P.items()):
        if pred in seen: continue
        h = old.get(pred, {})
        rows.append(dict(term=pred, kind='Datalog predicate', module=', '.join(sorted(files)), class_group='', in_owl='no', in_lp='yes',
                         **{k: h.get(k, '') for k in ['definition', 'source', 'notes', 'definition_source', 'plan_group']},
                         added_by=h.get('added_by') or 'generated 30 Nov'))
        seen.add(pred)
    n_countries = (REPO / 'ontology' / 'geography-data.owl').read_text(encoding='utf-8').count('core#Country"/>')
    rows.append(dict(term=f'({n_countries} countries)', kind='individual', module='geography (data)', class_group='Country', in_owl='yes',
                     in_lp='yes' if 'officialLanguageIn' in P else 'no', definition='Generated from CLDR 49 by scripts/build_cldr_export.py + build_geography.py',
                     source='CLDR 49', added_by='Bengisu', notes='listed in ontology/geography-data.owl', definition_source='', plan_group='Individuals'))
    for name, h in old.items():
        if name in seen or name in O or name.startswith('('): continue
        rows.append(dict(term=name, kind='', module='', class_group='', in_owl='no', in_lp='no', **{k: h.get(k, '') for k in ['definition', 'source', 'definition_source', 'plan_group']},
                         added_by=h.get('added_by', ''), notes='; '.join(['planned, not built'] + [n.strip() for n in h.get('notes', '').split(';') if n.strip() and n.strip() != 'planned, not built'])))
    order = {'class': 0, 'defined class': 1, 'object property': 2, 'data property': 3, 'Datalog predicate': 4, 'individual': 5, '': 6}
    rows.sort(key=lambda r: (order.get(r['kind'], 6), r['module'], r['term'].lower()))
    with open(CSV, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=COLS); w.writeheader(); w.writerows(rows)
    c = collections.Counter(r['kind'] or 'not built' for r in rows)
    print(f'{len(rows)} terms -> {CSV.relative_to(REPO)}:', dict(c))

if __name__ == '__main__':
    main()
