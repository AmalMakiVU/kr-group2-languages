"""Build docs/index.html: evaluation results + generated diagrams + the implementation map, in one page.

Inputs : results/eval_summary.json (scripts/run_evaluation.py), docs/implementation_map.md, ontology/*.owl, lp/*.rls
Needs  : pip install markdown rdflib ; Graphviz 'dot' on PATH for the diagrams (skipped with a note if missing)
Usage  : python scripts/build_report_page.py
"""
import json, html, pathlib, shutil, sys
import markdown
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import diagrams

REPO = pathlib.Path(__file__).resolve().parent.parent
E = html.escape

CSS = """
/* VOICE: a working lab notebook for a team, calm and exact
   IDEA: a results sheet pinned above the project's design binder
   PICTURE: a CQ x system grid, each cell coloured by outcome
   COLOUR and TYPE: white paper, ink #1b2330, blue #1f5f99 for OWL/defined, amber #b07800 for data, red #b00020 for negation; Inter
   LAYOUT: finding and grid first, then results tables, diagrams, the map */
:root{color-scheme:light;--bg:#ffffff;--ink:#1b2330;--mute:#5b6473;--line:#dde2ea;--blue:#1f5f99;--blue2:#e8f1fb;--ok:#e3f3e6;--okink:#1d6b34;--con:#fff3d6;--conink:#7a5300;--pen:#f1f2f5;--bad:#fde8ea;--badink:#a3001b}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 Inter,system-ui,sans-serif;overflow-x:clip}
.band{padding:clamp(24px,4vw,56px) max(5vw,16px);max-width:1240px;margin:auto}
h1{font-size:clamp(28px,4vw,44px);line-height:1.08;margin:0 0 12px;text-wrap:balance}
h2{font-size:26px;line-height:1.2;margin:40px 0 12px;border-top:1px solid var(--line);padding-top:24px}
h3{font-size:19px;margin:24px 0 8px}
.lead{font-size:18px;color:var(--mute);max-width:70ch;margin:0}
.nav{position:sticky;top:0;background:#fff;border-bottom:1px solid var(--line);z-index:5}
.nav div{display:flex;gap:18px;overflow-x:auto;padding:10px max(5vw,16px);max-width:1240px;margin:auto}
.nav a{flex:none;color:var(--blue);text-decoration:none;white-space:nowrap;font-weight:600;font-size:15px}
.top{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.15fr);gap:32px;align-items:start}
@media(max-width:860px){.top{grid-template-columns:minmax(0,1fr)}}
.figs{display:flex;flex-wrap:wrap;gap:24px;margin:20px 0 0}
.figs div{min-width:120px}.figs b{display:block;font-size:30px;line-height:1.1}.figs span{color:var(--mute);font-size:14px}
.grid{border-collapse:separate;border-spacing:3px;width:100%;font-size:14px}
.grid th{font-weight:600;text-align:left;padding:4px 6px;color:var(--mute)}
.grid td{padding:6px 8px;border-radius:6px;text-align:center;white-space:nowrap}
.m{background:var(--ok);color:var(--okink)}.c{background:var(--con);color:var(--conink)}.p{background:var(--pen);color:var(--mute)}.x{background:var(--bad);color:var(--badink)}.na{color:#b5bcc7}
.key{display:flex;flex-wrap:wrap;gap:12px;font-size:13px;color:var(--mute);margin-top:8px}.key i{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:5px;vertical-align:-1px}
table{border-collapse:collapse;width:100%;font-size:14px;margin:8px 0 18px}
th,td{border-bottom:1px solid var(--line);padding:7px 8px;text-align:left;vertical-align:top}
thead th{background:#f6f8fb;font-weight:600}
td.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.scroll{overflow-x:auto}
.diagram{border:1px solid var(--line);border-radius:10px;overflow:auto;max-height:80vh;background:#fff}
.diagram svg{display:block;height:auto}
.zoom{display:flex;gap:8px;margin:8px 0}.zoom button{font:inherit;font-size:14px;min-height:36px;padding:4px 12px;border:1px solid var(--line);border-radius:8px;background:#fff;color:var(--ink);cursor:pointer}
.zoom button:focus-visible,.nav a:focus-visible{outline:2px solid var(--blue);outline-offset:2px}
.legend{font-size:14px;color:var(--mute)}
.map{max-width:1100px}.map table{font-size:13.5px}.map code{background:#f3f5f8;padding:1px 4px;border-radius:4px}
small{color:var(--mute)}
@media(max-width:600px){table{font-size:13px}.stack thead{display:none}.stack tr{display:grid;padding-block:10px}.stack td{display:flow-root;border:0;padding:3px 0;padding-inline-start:8em;text-align:start}.stack td::before{content:attr(data-l);float:inline-start;width:7.5em;margin-inline-start:-8em;white-space:normal;color:var(--mute)}.stack td:empty{display:none}}
"""

def cls(m):
    if m == 'match': return 'm', '✓'
    if m.startswith('contrast'): return 'c', 'contrast'
    if m.startswith('pending'): return 'p', 'pending'
    if m == 'check': return 'p', 'check'
    if m == 'n/a': return 'na', '—'
    return 'x', '✗'

def main():
    S = json.loads((REPO / 'results' / 'eval_summary.json').read_text(encoding='utf-8'))
    rows, cnt, med = S['rows'], S['counts'], S['timing_median']
    parts = []
    for r in rows:
        k = (r['cq'], r['part'])
        if k not in parts: parts.append(k)
    by = {(r['cq'], r['part'], r['system']): r for r in rows}
    grid = ['<table class="grid"><thead><tr><th>CQ</th><th>part</th><th>OWL</th><th>Datalog</th></tr></thead><tbody>']
    for q, p in parts:
        cells = []
        for sysn in ('OWL', 'Datalog'):
            r = by.get((q, p, sysn))
            c, t = cls(r['match']) if r else ('na', '—')
            title = E(r['match']) if r else 'not answerable in this formalism'
            cells.append(f'<td class="{c}" title="{title}">{t}</td>')
        grid.append(f'<tr><th>{q}</th><th>{E(p) or "&nbsp;"}</th>{"".join(cells)}</tr>')
    grid.append('</tbody></table><div class="key"><span><i class="m"></i>matches expected</span><span><i class="c"></i>expected open-world contrast</span><span><i class="p"></i>pending / to check</span><span><i class="na" style="border:1px solid #ccd"></i>— not answerable (open world)</span></div>')

    ans = ['<div class="scroll"><table class="stack"><thead><tr><th>CQ</th><th>System</th><th>Class / predicate</th><th>#</th><th>Answer</th><th>Outcome</th></tr></thead><tbody>']
    for r in rows:
        c, _ = cls(r['match'])
        ans.append(f"<tr><td>{r['cq']} {E(r['part'])}</td><td>{r['system']}</td><td><code>{E(r['name'])}</code></td>"
                   f"<td class='num'>{r['count']}</td><td>{E(', '.join(r['answer'] or [])) if r['answer'] is not None else '—'}</td>"
                   f"<td><span class='{c}' style='padding:2px 6px;border-radius:5px'>{E(r['match'])}</span>{'<br><small>' + E(r['note']) + '</small>' if r['note'] else ''}</td></tr>")
    ans.append('</tbody></table></div>')
    con = ['<div class="scroll"><table class="stack"><thead><tr><th>Case</th><th>CQ</th><th>OWL (HermiT)</th><th>Datalog (Nemo)</th><th>What it shows</th></tr></thead><tbody>']
    for c in S['contrast']:
        con.append(f"<tr><td><b>{E(c['case'])}</b></td><td>{c['cq']}</td><td>{E(c['owl'])}</td><td>{E(c['datalog'])}</td><td>{E(c['point'])}</td></tr>")
    con.append('</tbody></table></div>')
    uni = ['<div class="scroll"><table class="stack"><thead><tr><th>Universal</th><th>Tested on</th><th>Follow</th><th>Exceptions</th><th>Not testable</th><th>Excluded</th></tr></thead><tbody>']
    for u in S['universals']:
        uni.append('<tr>' + ''.join(f'<td>{E(u[k]) or "—"}</td>' for k in ['universal', 'scope', 'followers', 'exceptions', 'not_testable', 'excluded']) + '</tr>')
    uni.append('</tbody></table></div>')

    # diagrams
    answers = {r['name'] for r in rows if r['system'] == 'Datalog'}
    if shutil.which('dot'):
        owl_svg, lp_svg = diagrams.svg(diagrams.owl_dot()), diagrams.svg(diagrams.lp_dot(answers))
    else:
        owl_svg = lp_svg = '<p><small>Graphviz (dot) not installed: diagrams skipped.</small></p>'
    def dia(i, s): return (f'<div class="zoom"><button data-z="{i}" data-f="1.25">Zoom in</button><button data-z="{i}" data-f="0.8">Zoom out</button>'
                           f'<button data-z="{i}" data-f="0">Fit width</button></div><div class="diagram" id="d{i}">{s}</div>')
    brief = markdown.markdown((REPO / 'docs' / 'team_brief.md').read_text(encoding='utf-8'), extensions=['tables', 'toc', 'sane_lists'])
    brief = brief.replace('<table>', '<div class="scroll"><table>').replace('</table>', '</table></div>')
    mp = markdown.markdown((REPO / 'docs' / 'implementation_map.md').read_text(encoding='utf-8'), extensions=['tables', 'toc', 'sane_lists'])
    mp = mp.replace('<table>', '<div class="scroll"><table>').replace('</table>', '</table></div>')

    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Group 2 KB map</title><link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&display=swap" rel="stylesheet">
<style>{CSS}</style></head><body>
<nav class="nav"><div><a href="#brief">Read this first</a><a href="#2-decisions-and-open-points-grouped-by-report-section">Decisions</a><a href="#3-report-checklist-checked-against-the-overleaf-export-of-3-dec">Report checklist</a><a href="#3a-section-2-fact-check-sources-and-kb-3-dec">Section 2 fact check</a><a href="#4-limitations-found-during-the-work">Limitations</a><a href="#5-sources-what-we-took-from-each">Sources</a><a href="#results">Results</a><a href="#contrast">Contrast cases</a><a href="#universals">Universals</a><a href="#timing">Timing</a><a href="#owl-diagram">OWL diagram</a><a href="#lp-diagram">Datalog diagram</a><a href="#map">Implementation map</a><a href="#meeting-1-dec-implemented-since-24-nov-and-open-points">Meeting 1 Dec</a><a href="#shared-working-doc-isabela-imported-1-dec">Shared doc</a></div></nav>
<main class="band" id="brief"><div class="map">{brief}</div></main>
<header class="band top" id="results">
<div><h1>{cnt['match']} of {cnt['total']} answers match; the {cnt['contrast']} differences are the open-world contrasts</h1>
<p class="lead">Typological KB of {S['kb_size']['languages']} languages, Group 2 (KR 2026). Every competency question run in OWL (HermiT) and Datalog (Nemo) and compared with the expected answers.</p>
<div class="figs"><div><b>{med['hermit_kb']:.2f} s</b><span>HermiT, full KB (median of {S['runs']})</span></div><div><b>{med['nemo_wall']*1000:.0f} ms</b><span>Nemo, all rules (wall clock)</span></div><div><b>{len(S['unsat'])}</b><span>unsatisfiable classes</span></div></div>
<p><small>Run {E(S['date'])} · Datalog files: {E(', '.join(S['lp_files']))} · generated by <code>scripts/run_evaluation.py</code> and <code>scripts/build_report_page.py</code></small></p></div>
<div>{''.join(grid)}</div></header>
<main class="band">
<h2>Answers per question</h2>{''.join(ans)}
<h2 id="contrast">Contrast cases: open world vs closed world</h2>{''.join(con)}
<h2 id="universals">Universals (research question): follow, exceptions, not testable</h2>
<p class="legend">Universals are tendencies, so they are reported as counts in the sample rather than as true/false (review F).</p>{''.join(uni)}
<h2 id="timing">Timing</h2><table><thead><tr><th>Reasoner</th><th>Median time</th></tr></thead><tbody>
<tr><td>HermiT on kb.owl (classification, incl. Java start-up)</td><td class="num">{med['hermit_kb']:.2f} s</td></tr>
<tr><td>HermiT on closure-data.owl</td><td class="num">{med['hermit_closure']:.2f} s</td></tr>
<tr><td>Nemo, all rules (wall clock incl. start-up)</td><td class="num">{med['nemo_wall']*1000:.0f} ms</td></tr>
<tr><td>Nemo, reasoning only (reported by Nemo)</td><td class="num">{(med['nemo_reasoning'] or 0)*1000:.0f} ms</td></tr></tbody></table>
<h2 id="owl-diagram">OWL diagram (generated from the .owl files)</h2>
<p class="legend">Boxes = modules. Blue boxes with ≡ = defined classes. Grey hollow arrows = subclass of. Blue arrows = object properties from domain to range (F functional, T transitive). Values in braces = the individuals of a value class. Yellow notes = generated data with instance counts.</p>{dia(0, owl_svg)}
<h2 id="lp-diagram">Datalog diagram (generated from lp/*.rls)</h2>
<p class="legend">Cylinders = predicates given by facts. Arrows = "used in the body of a rule for". Red dashed arrows = used under negation (~). Blue = predicates that answer a CQ.</p>{dia(1, lp_svg)}
<h2 id="map">Implementation map</h2><div class="map">{mp}</div>
</main>
<script>{{
const st={{}};
document.querySelectorAll('.zoom button').forEach(b=>b.addEventListener('click',()=>{{
 const i=b.dataset.z,f=+b.dataset.f,box=document.getElementById('d'+i),s=box.querySelector('svg');if(!s)return;
 const w0=s.viewBox.baseVal.width||s.getBBox().width;
 st[i]=f===0?box.clientWidth:(st[i]||box.clientWidth)*f;s.style.width=st[i]+'px';s.removeAttribute('height');}}));
document.querySelectorAll('.diagram svg').forEach((s,i)=>{{s.removeAttribute('height');s.style.width=Math.max(document.getElementById('d'+i).clientWidth*1.6,1400)+'px'}});
}}</script>
<script>new MutationObserver(()=>{{for(const c of document.querySelectorAll('.stack td:not([data-l])')){{let i=0,p=c;while(p=p.previousElementSibling)i+=p.colSpan;c.dataset.l=c.closest('table').rows[0].cells[i]?.textContent||''}}}}).observe(document,{{childList:true,subtree:true}})</script>
</body></html>"""
    (REPO / 'docs' / 'index.html').write_text(page, encoding='utf-8')
    print('docs/index.html', len(page) // 1024, 'KB')

if __name__ == '__main__':
    main()
