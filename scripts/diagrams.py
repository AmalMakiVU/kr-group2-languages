"""Generate the two diagrams (Graphviz DOT -> SVG) straight from the KB files, so they never go stale.
  owl_dot(): modules as boxes; classes, subclass links, object properties (domain -> range), defined classes, data files
  lp_dot():  Datalog predicates; facts -> rules -> answers; negated dependencies dashed
"""
import re, collections, pathlib, subprocess
import rdflib
from rdflib import RDF, RDFS, OWL, URIRef
from rdflib.collection import Collection

REPO = pathlib.Path(__file__).resolve().parent.parent
B = 'http://www.semanticweb.org/group2/languages/'
MODS = ['core', 'features', 'languages', 'writing', 'geography']
COL = dict(core='#f2f2f2', features='#e8f1fb', languages='#fdf1e3', writing='#eef7ea', geography='#f6ecf8')
def n(x): return str(x).split('#')[-1]
def esc(s): return s.replace('"', '\\"')

def owl_dot():
    g = {m: rdflib.Graph().parse(REPO / 'ontology' / f'{m}.owl', format='xml') for m in MODS}
    allg = rdflib.Graph()
    for x in g.values(): allg += x
    home = {}
    for m, x in g.items():
        for c in x.subjects(RDF.type, OWL.Class):
            if isinstance(c, URIRef) and str(c).startswith(B): home.setdefault(n(c), m) if str(c).startswith(B + m + '#') else None
    for m, x in g.items():
        for c in x.subjects(RDF.type, OWL.Class):
            if isinstance(c, URIRef) and str(c).startswith(B): home.setdefault(n(c), str(c).split('/')[-1].split('#')[0])
    defined = {n(c) for c in allg.subjects(OWL.equivalentClass, None) if isinstance(c, URIRef)}
    # value individuals per class (schema-level individuals only)
    vals = collections.defaultdict(list)
    for m in ['features', 'writing']:
        for i in g[m].subjects(RDF.type, OWL.NamedIndividual):
            for t in g[m].objects(i, RDF.type):
                if t != OWL.NamedIndividual and n(t) not in ('Language',): vals[n(t)].append(n(i))
    L = ['digraph owl {', 'graph [rankdir=LR, fontname="Helvetica", fontsize=11, nodesep=0.18, ranksep=0.5, bgcolor="white", compound=true];',
         'node [shape=box, style="rounded,filled", fillcolor=white, fontname="Helvetica", fontsize=10, height=0.3, margin="0.08,0.03"];',
         'edge [fontname="Helvetica", fontsize=8, color="#555555", arrowsize=0.6];']
    for m in MODS:
        L.append(f'subgraph cluster_{m} {{ label="{m}.owl"; style="rounded,filled"; fillcolor="{COL[m]}"; color="#999999"; fontsize=12;')
        for c, h in sorted(home.items()):
            if h != m: continue
            style = 'fillcolor="#cfe3f7", color="#1f5f99", penwidth=1.3' if c in defined else ''
            lab = c + (' ≡' if c in defined else '')
            if vals.get(c): lab += '\\n{' + ', '.join(vals[c][:7]) + (', …' if len(vals[c]) > 7 else '') + '}'
            L.append(f'"{c}" [label="{esc(lab)}" {", " + style if style else ""}];')
        L.append('}')
    for c, p in allg.subject_objects(RDFS.subClassOf):
        if isinstance(c, URIRef) and isinstance(p, URIRef) and n(c) in home and n(p) in home:
            L.append(f'"{n(c)}" -> "{n(p)}" [arrowhead=empty, color="#888888"];')
    for p in allg.subjects(RDF.type, OWL.ObjectProperty):
        d, r = allg.value(p, RDFS.domain), allg.value(p, RDFS.range)
        if isinstance(d, URIRef) and isinstance(r, URIRef) and n(d) in home and n(r) in home:
            fl = [n(t) for t in allg.objects(p, RDF.type) if n(t) in ('FunctionalProperty', 'TransitiveProperty')]
            tag = (' (F)' if 'FunctionalProperty' in fl else '') + (' (T)' if 'TransitiveProperty' in fl else '')
            L.append(f'"{n(d)}" -> "{n(r)}" [label="{n(p)}{tag}", color="#1f5f99", fontcolor="#1f5f99"];')
    # data files
    data = []
    for f in ['language-data.owl', 'geography-data.owl']:
        p = REPO / 'ontology' / f
        if not p.exists(): continue
        x = rdflib.Graph().parse(p, format='xml')
        cnt = collections.Counter(n(t) for i, t in x.subject_objects(RDF.type) if isinstance(i, URIRef) and t != OWL.NamedIndividual)
        cnt.pop('Ontology', None)
        data.append((f, cnt, len(x)))
    L.append('subgraph cluster_data { label="generated data"; style="rounded,dashed"; color="#999999"; fontsize=12;')
    for f, cnt, size in data:
        lab = f + '\\n' + '\\n'.join(f'{v} {k}' for k, v in cnt.most_common()) + f'\\n({size} triples)'
        L.append(f'"{f}" [label="{esc(lab)}", shape=note, fillcolor="#fffbe6"];')
    L.append('}')
    for f, cnt, _ in data:
        for k in cnt:
            if k in home: L.append(f'"{f}" -> "{k}" [style=dashed, color="#b08900", arrowhead=vee];')
    L.append('}')
    return '\n'.join(L)

def parse_rules():
    rules, facts = [], collections.defaultdict(set)
    for p in sorted((REPO / 'lp').glob('*.rls')):
        txt = re.sub(r'%[^\n]*', '', p.read_text(encoding='utf-8'))
        for st in re.split(r'\.(?=\s|$)', txt):
            st = ' '.join(st.split())
            if not st or st.startswith('@'): continue
            if ':-' in st:
                head, body = st.split(':-', 1)
                hp = re.match(r'\s*(\w+)', head).group(1)
                lits = re.findall(r'(~?)\s*([a-z]\w*)\s*\(', body)
                rules.append((p.stem, hp, [(neg == '~', b) for neg, b in lits]))
            else:
                m = re.match(r'\s*([a-z]\w*)\s*\(', st)
                if m: facts[m.group(1)].add(p.stem)
    return rules, facts

def lp_dot(answers=()):
    rules, facts = parse_rules()
    heads = collections.defaultdict(set)
    for f, h, _ in rules: heads[h].add(f)
    edges = set()
    for f, h, body in rules:
        for neg, b in body: edges.add((b, h, neg))
    preds = set(heads) | set(facts) | {b for b, _, _ in edges}
    files = sorted({f for f, _, _ in rules} | {x for s in facts.values() for x in s})
    pal = ['#e8f1fb', '#fdf1e3', '#eef7ea', '#f6ecf8', '#f2f2f2']
    L = ['digraph lp {', 'graph [rankdir=LR, fontname="Helvetica", fontsize=11, nodesep=0.15, ranksep=0.45, bgcolor="white"];',
         'node [shape=box, style="rounded,filled", fillcolor=white, fontname="Helvetica", fontsize=10, height=0.28, margin="0.07,0.03"];',
         'edge [color="#666666", arrowsize=0.55];']
    for i, f in enumerate(files):
        L.append(f'subgraph cluster_{f} {{ label="{f}.rls"; style="rounded,filled"; fillcolor="{pal[i % len(pal)]}"; color="#999999"; fontsize=12;')
        for p in sorted(preds):
            owner = sorted(heads[p])[0] if p in heads else (sorted(facts[p])[0] if p in facts else None)
            if owner != f: continue
            if p in answers: st = 'fillcolor="#cfe3f7", color="#1f5f99", penwidth=1.4'
            elif p not in heads: st = 'shape=cylinder, fillcolor="#fffbe6"'
            else: st = ''
            L.append(f'"{p}" [{st}];')
        L.append('}')
    for p in sorted(preds):
        if p not in heads and p not in facts: L.append(f'"{p}" [style="rounded,dashed", fillcolor="#ffffff", color="#b00020", fontcolor="#b00020", label="{p}\\n(no facts yet)"];')
    for b, h, neg in sorted(edges):
        L.append(f'"{b}" -> "{h}"' + (' [style=dashed, color="#b00020"]' if neg else '') + ';')
    L.append('}')
    return '\n'.join(L)

def svg(dot_src):
    # bytes in/out as UTF-8: Windows would otherwise encode with cp1252 and fail on symbols like ≡ and →
    r = subprocess.run(['dot', '-Tsvg', '-Gcharset=UTF-8'], input=dot_src.encode('utf-8'), capture_output=True)
    if r.returncode: raise RuntimeError(r.stderr.decode('utf-8', 'replace'))
    s = r.stdout.decode('utf-8')
    return s[s.find('<svg'):]

if __name__ == '__main__':
    out = REPO / 'docs'; out.mkdir(exist_ok=True)
    (out / 'owl_diagram.dot').write_text(owl_dot(), encoding='utf-8')
    (out / 'lp_diagram.dot').write_text(lp_dot(), encoding='utf-8')
    for k in ['owl', 'lp']:
        subprocess.run(['dot', '-Tpng', '-Gdpi=70', str(out / f'{k}_diagram.dot'), '-o', f'/tmp/{k}.png'])
    print('ok')
