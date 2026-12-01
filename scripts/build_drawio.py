"""Write docs/ontology-generated.drawio (two pages: OWL, Datalog) from the KB files.

Layout comes from Graphviz (same diagrams as docs/index.html); the result is an ordinary draw.io file,
so it can be hand-edited in diagrams.net afterwards. Re-running this script overwrites hand edits:
keep a copy of a hand-tuned version under another name.
Needs Graphviz 'dot' on PATH.  Usage: python scripts/build_drawio.py
"""
import json, pathlib, subprocess, sys, html
import xml.etree.ElementTree as ET
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import diagrams

REPO = pathlib.Path(__file__).resolve().parent.parent

def layout(dot_src):
    r = subprocess.run(['dot', '-Tjson'], input=dot_src.encode('utf-8'), capture_output=True)
    if r.returncode: raise RuntimeError(r.stderr.decode('utf-8', 'replace'))
    return json.loads(r.stdout.decode('utf-8'))

def page(root, name, g, pid):
    diagram = ET.SubElement(root, 'diagram', name=name, id=pid)
    model = ET.SubElement(diagram, 'mxGraphModel', dx='1400', dy='900', grid='1', gridSize='10', guides='1', tooltips='1',
                          connect='1', arrows='1', fold='1', page='1', pageScale='1', pageWidth='2400', pageHeight='1600',
                          math='0', shadow='0', background='#FFFFFF')
    cells = ET.SubElement(model, 'root')
    ET.SubElement(cells, 'mxCell', id='0'); ET.SubElement(cells, 'mxCell', id='1', parent='0')
    H = float(g['bb'].split(',')[3]) + 20
    def cell(id_, value, style, x, y, w, h):
        c = ET.SubElement(cells, 'mxCell', id=id_, value=value, style=style, vertex='1', parent='1')
        ET.SubElement(c, 'mxGeometry', x=f'{x:.1f}', y=f'{y:.1f}', width=f'{w:.1f}', height=f'{h:.1f}', **{'as': 'geometry'})
    objs = g.get('objects', [])
    # clusters first (drawn behind)
    for o in objs:
        if 'bb' in o and o.get('name', '').startswith('cluster'):
            x0, y0, x1, y1 = map(float, o['bb'].split(','))
            dashed = 'dashed=1;' if 'dashed' in o.get('style', '') else ''
            cell(f"c{o['_gvid']}", html.escape(o.get('label', '')),
                 f"rounded=1;arcSize=3;whiteSpace=wrap;html=1;verticalAlign=top;align=center;fontStyle=1;fontSize=13;"
                 f"fillColor={o.get('fillcolor', '#ffffff')};strokeColor={o.get('color', '#999999')};{dashed}",
                 x0, H - y1, x1 - x0, y1 - y0)
    for o in objs:
        if 'pos' not in o: continue
        cx, cy = map(float, o['pos'].split(','))
        w, h = float(o['width']) * 72, float(o['height']) * 72
        lab = html.escape(o.get('label', o['name']).replace('\\n', '\n')).replace('\n', '<br>')
        shape = o.get('shape', 'box')
        st = 'whiteSpace=wrap;html=1;fontSize=11;'
        st += {'note': 'shape=note;size=12;', 'cylinder': 'shape=cylinder3;boundedLbl=1;size=6;'}.get(shape, 'rounded=1;')
        st += f"fillColor={o.get('fillcolor', '#ffffff')};strokeColor={o.get('color', '#000000')};"
        if o.get('fontcolor'): st += f"fontColor={o['fontcolor']};"
        if 'dashed' in o.get('style', ''): st += 'dashed=1;'
        if o.get('penwidth'): st += f"strokeWidth={o['penwidth']};"
        cell(f"n{o['_gvid']}", lab, st, cx - w / 2, H - cy - h / 2, w, h)
    for e in g.get('edges', []):
        st = f"html=1;curved=1;fontSize=9;strokeColor={e.get('color', '#666666')};"
        st += 'endArrow=block;endFill=0;' if e.get('arrowhead') == 'empty' else 'endArrow=classic;endSize=5;'
        if e.get('style') == 'dashed': st += 'dashed=1;'
        if e.get('fontcolor'): st += f"fontColor={e['fontcolor']};"
        c = ET.SubElement(cells, 'mxCell', id=f"e{e['_gvid']}", value=html.escape(e.get('label', '')), style=st, edge='1',
                          parent='1', source=f"n{e['tail']}", target=f"n{e['head']}")
        geo = ET.SubElement(c, 'mxGeometry', relative='1', **{'as': 'geometry'})
        pts = [p for p in e.get('pos', '').split() if not p.startswith(('e,', 's,'))]
        if len(pts) > 4:
            arr = ET.SubElement(geo, 'Array', **{'as': 'points'})
            for p in pts[2:-2:3]:
                x, y = map(float, p.split(','))
                ET.SubElement(arr, 'mxPoint', x=f'{x:.1f}', y=f'{H - y:.1f}')

def main():
    root = ET.Element('mxfile', host='app.diagrams.net', type='device')
    page(root, 'OWL (modules + data)', layout(diagrams.owl_dot()), 'owl')
    page(root, 'Datalog (rules)', layout(diagrams.lp_dot()), 'lp')
    out = REPO / 'docs' / 'ontology-generated.drawio'
    ET.ElementTree(root).write(out, encoding='utf-8', xml_declaration=False)
    print(out.relative_to(REPO), out.stat().st_size // 1024, 'KB')

if __name__ == '__main__':
    main()
