"""Evaluation: run every competency question in both KBs, compare with the expected answers, time both reasoners.

  OWL      : HermiT (via owlready2) on ontology/kb.owl, and on ontology/closure-data.owl (Q8 with closure)
  Datalog  : Nemo on all lp/*.rls files merged into one program

Usage:
  python scripts/run_evaluation.py --nemo PATH/TO/nmo(.exe) [--runs 5]
Writes (all generated):
  results/eval_answers.csv     one row per CQ part and system: answer, count, expected, match
  results/eval_contrast.csv    side-by-side contrast cases (open world vs closed world)
  results/eval_universals.csv  followers / exceptions / not testable per universal (research question)
  results/eval_timings.csv     reasoning time per run
  results/eval_summary.json    everything above, for the HTML page (scripts/build_report_page.py)
"""
import argparse, csv, json, os, re, statistics, subprocess, sys, tempfile, time, warnings, pathlib, collections

REPO = pathlib.Path(__file__).resolve().parent.parent
B = 'http://www.semanticweb.org/group2/languages/'
OUT = REPO / 'results'

# ---- competency questions: (id, part, question, OWL class, Datalog predicate, expected, note) ----
# OWL class None = not answerable in OWL (open world). Expected answers from the shared doc / decision log.
CQS = [
 ('Q1', 'VO', 'Which languages are VO?', 'features#VOLanguage', 'voLanguage',
  ['Dutch','English','Finnish','French','German','Hungarian','Italian','Mandarin','Polish','Russian','SerbianCroatianBosnian','StandardArabic','Swahili','Vietnamese','Yoruba','Zulu'], 'includes the three two-order languages (WALS 81B)'),
 ('Q1', 'OV', 'Which languages are OV?', 'features#OVLanguage', 'ovLanguage',
  ['Amharic','Dutch','German','Hindi','Hungarian','Japanese','Persian','Turkish'], ''),
 ('Q1', 'no dominant order', 'Which languages have no dominant word order?', 'features#NoDominantOrderLanguage', 'noDominantOrderLanguage',
  ['Dutch','German','Hungarian'], 'derived: VO and OV'),
 ('Q1', 'not recorded', 'For which languages is no word order recorded?', None, 'wordOrderNotRecorded',
  ['Latin'], 'OWL cannot list missing facts (open world)'),
 ('Q2', '', 'Which languages are Indo-European, directly or through intermediate stages?', 'languages#IndoEuropeanLanguage', 'indoEuropeanLanguage',
  ['Dutch','English','French','German','Hindi','Italian','Latin','Persian','Polish','Russian','SerbianCroatianBosnian'], 'proto-languages excluded (AttestedLanguage)'),
 ('Q3', 'counterexamples', 'Do vowel-harmony languages have large vowel inventories? (counterexamples)', 'features#Q3Counterexample', 'q3Counterexample',
  [], 'no counterexample'),
 ('Q3', 'harmony languages', 'Which languages have vowel harmony?', 'features#VowelHarmonyLanguage', 'vowelHarmonyLanguage',
  ['Finnish','Hungarian','Turkish','Yoruba'], ''),
 ('Q4', '', 'Which languages have marked consonants (ejectives, clicks, pharyngeals)?', 'features#MarkedConsonantLanguage', 'markedConsonantLanguage',
  ['Amharic','StandardArabic','Zulu'], ''),
 ('Q5', '', 'Which languages are official in at least two countries and written in at least two writing systems?', 'languages#MultiCountryMultiScriptLanguage', 'multiCountryMultiScriptLanguage',
  ['SerbianCroatianBosnian'], 'CLDR 49: Japanese is official in Japan only (Palau lists English); with Wikidata P37 Japanese was an answer too'),
 ('Q6', 'shared reading', 'Which families have no writing system shared by all their members?', None, 'familyWithoutSharedWritingSystem',
  ['AfroAsiatic','IndoEuropean','IndoIranian','Semitic','Slavic'], 'closed world ("for all members"); parents of the three expected families included'),
 ('Q7', '', 'Which families contain both an isolating and a concatenative language?', 'features#MixedMorphologyFamily', 'mixedMorphologyFamily',
  ['AtlanticCongo'], 'two different languages (Q7 reading, to confirm)'),
 ('Q8', 'open world', 'Which languages violate Universal 4 (SOV only, but prepositions)?', 'features#Universal4Violator', 'universal4Violator',
  ['Persian'], 'OWL without closure axioms'),
 ('Q8', 'with closure', 'Universal 4 violators, OWL with closure axioms', 'features#Universal4Violator@closure', None,
  ['Persian'], 'closure-data.owl'),
 ('Q8', 'followers', 'Which languages follow Universal 4 (SOV only, postpositions)?', 'features#Universal4Follower', 'universal4Follower',
  ['Hindi','Japanese','Turkish'], 'OWL without closure axioms'),
 ('Q8', 'followers, with closure', 'Universal 4 followers, OWL with closure axioms', 'features#Universal4Follower@closure', None,
  ['Hindi','Japanese','Turkish'], 'closure-data.owl; each follower is inferred to follow the individual Universal4'),
 ('Q3', 'followers', 'Which vowel-harmony languages have a large inventory (follow the Q3 tendency)?', 'features#HarmonyLargeInventoryFollower', 'harmonyLargeInventoryFollower',
  ['Finnish','Hungarian','Turkish','Yoruba'], ''),
 ('Q9', '', 'Which tonal languages are also isolating?', 'features#TonalIsolatingLanguage', 'tonalIsolatingLanguage',
  ['Mandarin','Vietnamese','Yoruba'], ''),
 ('Q10', 'broad', 'Which countries have official languages with both VO and OV order? (a two-order language counts on its own)', 'geography#MixedOrderCountry', 'mixedOrderCountry',
  None, 'broad reading: German, Dutch, Hungarian make a country mixed by themselves'),
 ('Q10', 'strict', 'Which countries have a VO-only and an OV-only official language?', 'languages#MixedOrderCountryStrict', 'mixedOrderCountryStrict',
  ['India'], 'strict reading (answer, decided 1 Dec); CLDR 49 official + de facto official; with Wikidata P37 also Palau'),
 ('Q10', 'strict, with closure', 'Q10 strict, OWL with closure axioms', 'languages#MixedOrderCountryStrict@closure', None,
  ['India'], 'closure-data.owl'),
 ('Q11', 'fixed', 'Which languages have fixed stress?', 'features#FixedStressLanguage', 'fixedStressLanguage',
  ['Finnish','Hungarian','Persian','Polish','Swahili','Zulu'], ''),
 ('Q11', 'not fixed', 'Which languages have no fixed stress?', 'features#NoFixedStressLanguage', 'noFixedStressLanguage',
  ['Dutch','English','French','German','Hindi','Italian','Mandarin','Russian','SerbianCroatianBosnian','Turkish'], 'French, Turkish: sources conflict'),
 ('Q11', 'not recorded', 'For which languages is stress not recorded?', None, 'stressNotRecorded',
  ['Amharic','Japanese','Latin','StandardArabic','Vietnamese','Yoruba'], ''),
]

def owl_run(top, classes, runs):
    import owlready2 as o
    warnings.filterwarnings('ignore')
    times, answers = [], {}
    for _ in range(runs):
        w = o.World(); o.onto_path.append(str(REPO / 'ontology'))
        path = REPO / 'ontology' / top
        with open(path, 'rb') as f:          # file object: Windows paths break owlready's own file:// handling
            w.get_ontology(path.as_uri()).load(fileobj=f)
        t = time.perf_counter()
        with w:
            o.sync_reasoner_hermit(w, infer_property_values=False, debug=0)
        times.append(time.perf_counter() - t)
        unsat = [str(c) for c in w.inconsistent_classes()]
        for c in classes:
            cls = w[B + c]
            answers[c] = sorted({i.name for i in cls.instances()}) if cls is not None else None
    return answers, times, unsat

def nemo_run(nmo, runs):
    prog = '\n'.join(p.read_text(encoding='utf-8') for p in sorted((REPO / 'lp').glob('*.rls')))
    tmp = pathlib.Path(tempfile.mkdtemp()); (tmp / 'all.rls').write_text(prog, encoding='utf-8')
    times, internal = [], []
    for _ in range(runs):
        out = tmp / 'out'
        t = time.perf_counter()
        r = subprocess.run([nmo, '-e', 'all', '-D', str(out), '--overwrite-results', str(tmp / 'all.rls')],
                           capture_output=True, text=True)
        times.append(time.perf_counter() - t)
        if r.returncode != 0:
            sys.exit('Nemo failed:\n' + r.stderr)
        m = re.search(r'Reasoning:\s+(\d+)ms', r.stdout + r.stderr)
        internal.append(int(m.group(1)) / 1000 if m else None)
    tables = {}
    for f in out.glob('*.csv*'):
        rows = [l.strip().split(',') for l in open(f, encoding='utf-8') if l.strip()]
        tables[f.name.split('.')[0]] = rows
    return tables, times, internal

def match(ans, exp):
    if ans is None: return 'n/a'
    if exp is None: return 'check'
    a, e = set(ans), set(exp)
    if a == e: return 'match'
    if a > e: return 'extra: ' + ', '.join(sorted(a - e))
    if a < e: return 'missing: ' + ', '.join(sorted(e - a))
    return f"differs (extra {', '.join(sorted(a - e))}; missing {', '.join(sorted(e - a))})"

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--nemo', default='nmo'); ap.add_argument('--runs', type=int, default=5)
    a = ap.parse_args(); OUT.mkdir(exist_ok=True)
    open_classes = [c[3] for c in CQS if c[3] and '@' not in c[3]] + ['features#TonalLanguage', 'features#NonTonalLanguage',
                    'features#IsolatingLanguage', 'features#ConcatenativeLanguage']
    print('HermiT on kb.owl ...'); owl, t_owl, unsat = owl_run('kb.owl', open_classes, a.runs)
    print('HermiT on closure-data.owl ...'); owlc, t_owlc, unsatc = owl_run('closure-data.owl', ['features#Universal4Violator', 'features#Universal4Follower', 'languages#MixedOrderCountryStrict'], a.runs)
    print('Nemo on lp/*.rls ...'); dl, t_dl, t_dl_int = nemo_run(a.nemo, a.runs)
    one = lambda p: sorted({r[0] for r in dl.get(p, [])}) if p in dl else None

    rows = []
    # mismatches that are the point of the comparison (OWL open world), not errors
    CONTRAST = {('Q7', ''): 'contrast (expected): OWL cannot require two different members',
                ('Q8', 'open world'): 'contrast (expected): needs closure axioms',
                ('Q10', 'strict'): 'contrast (expected): needs closure axioms',
                ('Q8', 'followers'): 'contrast (expected): needs closure axioms'}
    geo_missing = not dl.get('officialLanguageIn')
    for q, part, text, oc, pred, exp, note in CQS:
        if oc:
            ans = owlc[oc.split('@')[0]] if oc.endswith('@closure') else owl[oc]
            m = match(ans, exp)
            if m not in ('match', 'check') and (q, part) in CONTRAST: m = CONTRAST[(q, part)]
            rows.append(dict(cq=q, part=part, question=text, system='OWL', name=oc.split('#')[1].replace('@closure', ' (closure)'),
                             answer=ans, count=len(ans) if ans is not None else '', expected=exp, match=m, note=note))
        if pred:
            ans = one(pred)
            if q in ('Q5', 'Q10') and geo_missing: ans = None
            rows.append(dict(cq=q, part=part, question=text, system='Datalog', name=pred,
                             answer=ans, count=len(ans) if ans is not None else '', expected=exp,
                             match=match(ans, exp) if ans is not None else 'pending (rules not in lp/ yet)', note=note))
    with open(OUT / 'eval_answers.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f); w.writerow(['cq', 'part', 'system', 'class_or_predicate', 'count', 'answer', 'expected', 'match', 'note'])
        for r in rows:
            w.writerow([r['cq'], r['part'], r['system'], r['name'], r['count'], '; '.join(r['answer'] or []),
                        '; '.join(r['expected'] or []) if r['expected'] is not None else '', r['match'], r['note']])

    # contrast cases
    langs = one('attestedLanguage') or []
    tonal, nontonal = owl['features#TonalLanguage'], owl['features#NonTonalLanguage']
    contrast = [
     dict(case='Unknown values (tone)', cq='Q9', owl=f"tonal {len(tonal)}, non-tonal {len(nontonal)}, unclassified {len(set(langs)-set(tonal)-set(nontonal))}: " + ', '.join(sorted(set(langs)-set(tonal)-set(nontonal))),
          datalog=f"toneNotRecorded: {', '.join(one('toneNotRecorded') or [])}; naive ~tonalLanguage gives {len(one('naiveNonTonalLanguage') or [])} non-tonal (wrong for the unrecorded ones)",
          point='Open world leaves unknowns unclassified for free; closed world needs a guard (known-no facts), otherwise missing = false.'),
     dict(case='Unknown values (word order)', cq='Q1', owl='Latin is in no class; OWL cannot return "not recorded"',
          datalog='wordOrderNotRecorded: ' + ', '.join(one('wordOrderNotRecorded') or []),
          point='Listing missing facts needs negation as failure.'),
     dict(case='Two different members', cq='Q7', owl='MixedMorphologyFamily: ' + ', '.join(owl['features#MixedMorphologyFamily']),
          datalog='mixedMorphologyFamily: ' + ', '.join(one('mixedMorphologyFamily') or []),
          point='OWL cannot require two DIFFERENT members: Mandarin (isolating/concatenative) alone makes Sino-Tibetan mixed. Datalog uses ?L1 != ?L2.'),
     dict(case='Closure (Universal 4)', cq='Q8', owl=f"without closure: {', '.join(owl['features#Universal4Violator']) or 'none'}; with closure: {', '.join(owlc['features#Universal4Violator']) or 'none'}",
          datalog='universal4Violator: ' + ', '.join(one('universal4Violator') or []),
          point=f"OWL needs one closure axiom per language with a recorded word order ({len(one('hasSomeWordOrder') or [])} axioms); Datalog needs one negated literal."),
     dict(case='For-all over family members', cq='Q6', owl='not expressible under the open world (a member with an unrecorded script could exist)',
          datalog='shared reading: ' + ', '.join(one('familyWithoutSharedWritingSystem') or []) + '; variety reading: ' + ', '.join(one('familyWithSeveralWritingSystems') or []),
          point='Universal quantification over the members of a family needs a closed world.'),
     dict(case='Data check (functional properties)', cq='all', owl='a second value for a functional property would make the KB inconsistent (HermiT: consistent)',
          datalog='functionalClash: ' + (', '.join(r[0] + '/' + r[1] for r in dl.get('functionalClash', [])) or 'none'),
          point='OWL rejects contradictory data as a whole; Datalog lists the offending facts.'),
    ]
    with open(OUT / 'eval_contrast.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=['case', 'cq', 'owl', 'datalog', 'point']); w.writeheader(); w.writerows(contrast)

    # universals (research question): followers / exceptions / not testable
    wo = collections.defaultdict(set); [wo[r[0]].add(r[1]) for r in dl.get('hasWordOrder', [])]
    ad = {r[0]: r[1] for r in dl.get('hasAdposition', [])}
    sov_only = sorted(l for l, s in wo.items() if s == {'SOV'})
    vh = one('vowelHarmonyLanguage') or []; inv = {r[0]: r[1] for r in dl.get('hasVowelInventory', [])}
    universals = [
     dict(universal='Universal 4: SOV languages have postpositions (Greenberg 1963)', scope=f"SOV-only languages ({len(sov_only)})",
          followers=', '.join(l for l in sov_only if ad.get(l) == 'Postpositions'),
          exceptions=', '.join(l for l in sov_only if ad.get(l) == 'Prepositions'),
          not_testable=', '.join(f"{l} ({ad.get(l, 'no value')})" for l in sov_only if ad.get(l) not in ('Postpositions', 'Prepositions')),
          excluded='two dominant orders: ' + ', '.join(sorted(l for l, s in wo.items() if 'SOV' in s and len(s) > 1))),
     dict(universal='Vowel harmony implies a large vowel inventory (Q3)', scope=f"vowel-harmony languages ({len(vh)})",
          followers=', '.join(l for l in vh if inv.get(l) == 'LargeVowelInventory'),
          exceptions=', '.join(l for l in vh if l in inv and inv[l] != 'LargeVowelInventory'),
          not_testable=', '.join(l for l in vh if l not in inv), excluded=''),
    ]
    with open(OUT / 'eval_universals.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(universals[0])); w.writeheader(); w.writerows(universals)

    timing = dict(hermit_kb=t_owl, hermit_closure=t_owlc, nemo_wall=t_dl, nemo_reasoning=t_dl_int)
    with open(OUT / 'eval_timings.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f); w.writerow(['run', 'hermit_kb_s', 'hermit_closure_s', 'nemo_wall_s', 'nemo_reasoning_s'])
        for i in range(a.runs): w.writerow([i + 1, f'{t_owl[i]:.3f}', f'{t_owlc[i]:.3f}', f'{t_dl[i]:.3f}', t_dl_int[i]])
    med = {k: statistics.median([x for x in v if x is not None]) if any(x is not None for x in v) else None for k, v in timing.items()}
    summary = dict(date=time.strftime('%Y-%m-%d %H:%M'), runs=a.runs, unsat=unsat + unsatc, rows=rows, contrast=contrast,
                   universals=universals, timing_median=med, lp_files=[p.name for p in sorted((REPO / 'lp').glob('*.rls'))],
                   kb_size=dict(languages=len(langs)))
    (OUT / 'eval_summary.json').write_text(json.dumps(summary, indent=1), encoding='utf-8')
    ok = sum(r['match'] == 'match' for r in rows)
    summary['counts'] = dict(match=ok, total=len(rows), contrast=sum(r['match'].startswith('contrast') for r in rows),
                             pending=sum(r['match'].startswith('pending') for r in rows), check=sum(r['match'] == 'check' for r in rows))
    (OUT / 'eval_summary.json').write_text(json.dumps(summary, indent=1), encoding='utf-8')
    print(f"{ok}/{len(rows)} answers match; median HermiT {med['hermit_kb']:.2f}s, Nemo {med['nemo_wall']:.3f}s; unsat {unsat + unsatc}")
    for r in rows:
        if r['match'] != 'match': print(f"  {r['cq']} {r['part']} {r['system']}: {r['match']}")

if __name__ == '__main__':
    main()
