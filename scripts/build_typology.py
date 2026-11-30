"""Build data/typology_values.csv for the features module (Q1, Q3, Q4, Q7, Q8, Q9, Q11).

Sources (CLDF releases, cloned from GitHub):
  WALS Online v2020.6   https://github.com/cldf-datasets/wals
  PHOIBLE 2.0           https://github.com/cldf-datasets/phoible
Vowel harmony has no WALS feature: values come from the literature (see SOURCES below).

Usage:
  python scripts/build_typology.py --wals PATH/wals/cldf --phoible PATH/phoible/cldf
Writes data/typology_values.csv with one row per language, property and value.
Missing values are left out on purpose (open world): "no row" means "not recorded".
"""
import argparse, csv, collections, pathlib, unicodedata

# language name in our KB -> (WALS code, Glottocode)
LANGS = {
    'English': ('eng', 'stan1293'), 'German': ('ger', 'stan1295'), 'Dutch': ('dut', 'dutc1256'),
    'French': ('fre', 'stan1290'), 'Italian': ('ita', 'ital1282'), 'Latin': (None, 'lati1261'),
    'Hindi': ('hin', 'hind1269'), 'Persian': ('prs', 'west2369'), 'Russian': ('rus', 'russ1263'),
    'Polish': ('pol', 'poli1260'), 'SerbianCroatianBosnian': ('scr', 'sout1528'),
    'Turkish': ('tur', 'nucl1301'), 'Finnish': ('fin', 'finn1318'), 'Hungarian': ('hun', 'hung1274'),
    'Japanese': ('jpn', 'nucl1643'), 'Mandarin': ('mnd', 'mand1415'), 'Vietnamese': ('vie', 'viet1252'),
    'StandardArabic': ('ams', 'stan1318'), 'Amharic': ('amh', 'amha1245'), 'Swahili': ('swa', 'swah1253'),
    'Zulu': ('zul', 'zulu1248'), 'Yoruba': ('yor', 'yoru1245'),
}

# WALS value name -> individual name in features.owl
MAP = {
    '81A': {'SOV': 'SOV', 'SVO': 'SVO', 'VSO': 'VSO', 'VOS': 'VOS', 'OVS': 'OVS', 'OSV': 'OSV'},
    '81B': {'SOV or SVO': ['SOV', 'SVO'], 'VSO or VOS': ['VSO', 'VOS'], 'SVO or VSO': ['SVO', 'VSO'],
            'SVO or VOS': ['SVO', 'VOS'], 'SOV or OVS': ['SOV', 'OVS']},
    '85A': {'Prepositions': 'Prepositions', 'Postpositions': 'Postpositions', 'No dominant order': 'NoDominantAdposition'},
    '2A': {'Small (2-4)': 'SmallVowelInventory', 'Average (5-6)': 'AverageVowelInventory', 'Large (7-14)': 'LargeVowelInventory'},
    '13A': {'No tones': 'NoTones', 'Simple tone system': 'SimpleTone', 'Complex tone system': 'ComplexTone'},
    '14A': {'No fixed stress': 'NoFixedStress', 'Initial': 'InitialStress', 'Penultimate': 'PenultimateStress', 'Ultimate': 'FinalStress'},
    '20A': {'Exclusively concatenative': 'ExclusivelyConcatenative', 'Exclusively isolating': 'ExclusivelyIsolating',
            'Exclusively tonal': 'ExclusivelyTonal', 'Tonal/isolating': 'TonalIsolating', 'Tonal/concatenative': 'TonalConcatenative',
            'Ablaut/concatenative': 'AblautConcatenative', 'Isolating/concatenative': 'IsolatingConcatenative'},
}
PROP = {'81A': 'hasWordOrder', '81B': 'hasWordOrder', '85A': 'hasAdposition', '2A': 'hasVowelInventory',
        '13A': 'hasTone', '14A': 'hasStress', '20A': 'hasMorphType'}

# Known source conflicts, kept as notes (decided by the writing-module owner, D18)
NOTES = {
    ('French', '14A'): 'conflict: textbooks often give final stress',
    ('Turkish', '14A'): 'conflict: textbooks often give final stress',
    ('Hungarian', '81B'): 'Grambank: verb-final',
    ('Amharic', '85A'): 'Greenberg: prepositions',
}

# Vowel harmony: literature, not WALS (pages checked against the books, see the Data research tab)
HARMONY = {
    'Turkish': 'Goksel and Kerslake 2005, Turkish: A Comprehensive Grammar (Routledge), pp. 21-25',
    'Finnish': 'Karlsson 2015, Finnish: A Comprehensive Grammar, 3rd ed. (Routledge), pp. 16-18',
    'Hungarian': 'Hayes and Londe 2006, Phonology 23(1), p. 62',
    'Yoruba': 'Archangeli and Pulleyblank 1989, Linguistic Inquiry 20(2), pp. 173-217',
}

# PHOIBLE has Serbian-Croatian-Bosnian only under the dialect-level codes
PHOIBLE_CODES = {'sout1528': ['croa1245', 'serb1264']}

# Vowel qualities as in WALS 2A: length, nasality and other diacritics don't add, diphthongs don't count
BASE_VOWELS = set('aeiouyæøœɐɑɒɔəɛɜɞɤɨɪɯɵɶʉʊʌʏɘ')

def quality(segment):
    letters = [ch for ch in unicodedata.normalize('NFD', segment) if ch in BASE_VOWELS]
    return letters[0] if len(letters) == 1 else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--wals', required=True); ap.add_argument('--phoible', required=True)
    ap.add_argument('--out', default='data/typology_values.csv')
    a = ap.parse_args()
    W, Ph = pathlib.Path(a.wals), pathlib.Path(a.phoible)
    codes = {r['ID']: r['Name'] for r in csv.DictReader(open(W / 'codes.csv', encoding='utf-8'))}
    val = {}
    for r in csv.DictReader(open(W / 'values.csv', encoding='utf-8')):
        val[(r['Language_ID'], r['Parameter_ID'])] = codes.get(r['Code_ID'], r['Value'])
    rows = []
    def add(lang, prop, value, source, note=''):
        rows.append({'language': lang, 'glottocode': LANGS[lang][1], 'property': prop, 'value': value,
                     'source': source, 'note': note})
    for lang, (w, g) in LANGS.items():
        if not w:
            continue
        for f in ['81A', '85A', '2A', '13A', '14A', '20A']:
            v = val.get((w, f))
            if v is None:
                continue
            if f == '81A' and v == 'No dominant order':
                v2 = val.get((w, '81B'))
                for o in MAP['81B'].get(v2, []):
                    add(lang, 'hasWordOrder', o, f'WALS 81B ({w})', NOTES.get((lang, '81B'), '81A: no dominant order'))
                continue
            m = MAP[f].get(v)
            if m is None:
                print(f'skip {lang} {f}: {v}')
                continue
            add(lang, PROP[f], m, f'WALS {f} ({w})', NOTES.get((lang, f), ''))
        # marked consonants from WALS 7A / 19A
        v7 = val.get((w, '7A'), '')
        if 'Ejectives' in v7:
            add(lang, 'hasPhoneme', 'EjectiveConsonant', f'WALS 7A ({w})')
        v19 = val.get((w, '19A'), '')
        if 'Clicks' in v19:
            add(lang, 'hasPhoneme', 'ClickConsonant', f'WALS 19A ({w})')
        if 'haryngeal' in v19:
            add(lang, 'hasPhoneme', 'PharyngealConsonant', f'WALS 19A ({w})')
    # marked consonants from PHOIBLE where WALS has no value
    inv = collections.defaultdict(set)
    srcid = {r['ID']: r['Inventory_source_ID'] for r in csv.DictReader(open(Ph / 'inventories.csv', encoding='utf-8'))}
    for r in csv.DictReader(open(Ph / 'values.csv', encoding='utf-8')):
        inv[(r['Language_ID'], r['Inventory_ID'])].add(r['Value'])
    have = {(r['language'], r['value']) for r in rows if r['property'] == 'hasPhoneme'}
    for lang, (w, g) in LANGS.items():
        for (l, i), segs in inv.items():
            if l != g:
                continue
            found = {'EjectiveConsonant': any('ʼ' in s for s in segs),
                     'ClickConsonant': any(c in s for s in segs for c in 'ǀǁǃǂʘ'),
                     'PharyngealConsonant': any(('ħ' in s or 'ʕ' in s) for s in segs)}
            for k, ok in found.items():
                if ok and (lang, k) not in have:
                    add(lang, 'hasPhoneme', k, f'PHOIBLE 2.0 inventory {i} ({srcid[i]})')
                    have.add((lang, k))
    # Vowel inventory from PHOIBLE where WALS 2A has no value (source order: WALS first, D18)
    # The smallest inventory decides, so a language only counts as large if every source agrees
    vowel = {r['Name'] for r in csv.DictReader(open(Ph / 'parameters.csv', encoding='utf-8')) if r['SegmentClass'] == 'vowel'}
    have_v = {r['language'] for r in rows if r['property'] == 'hasVowelInventory'}
    for lang, (w, g) in LANGS.items():
        if lang in have_v:
            continue
        counts = {}
        for (l, i), segs in inv.items():
            if l == g or l in PHOIBLE_CODES.get(g, []):
                counts[i] = len({quality(s) for s in segs if s in vowel} - {None})
        if not counts:
            continue
        smallest = min(counts.values())
        if smallest >= 7:
            size = 'LargeVowelInventory'
        elif smallest >= 5:
            size = 'AverageVowelInventory'
        else:
            size = 'SmallVowelInventory'
        ids = sorted(counts, key=int)
        add(lang, 'hasVowelInventory', size, 'PHOIBLE 2.0 inventories ' + ' '.join(ids),
            'no WALS 2A value; vowel qualities per inventory: ' + ' '.join(str(counts[i]) for i in ids))
    for lang, src in HARMONY.items():
        add(lang, 'hasProcess', 'VowelHarmony', src, 'literature')
    out = pathlib.Path(a.out); out.parent.mkdir(exist_ok=True)
    with open(out, 'w', newline='', encoding='utf-8') as f:
        wr = csv.DictWriter(f, fieldnames=['language', 'glottocode', 'property', 'value', 'source', 'note'], lineterminator='\n')
        wr.writeheader(); wr.writerows(rows)
    print(f'{len(rows)} rows -> {out}')

if __name__ == '__main__':
    main()
