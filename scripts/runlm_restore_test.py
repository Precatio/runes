"""Kan runavkodaren (src/runlm.py) fylla i förlorade runor? Maskeringsprov: på provstenar där Rundatas ord täcker
den huggna texten döljs runor som vi känner – dels 1–4 runor inne i ett ord, dels ett helt ord – och modellen fyller
i dem utan att ha tränats på stenen (femfaldigt, samma stenar och delning som scripts/runlm_calibrate.py).
Mäter hur ofta den första fyllnaden är rätt, om rätt fyllnad finns bland de tre första, och om modellens
sannolikhet för sin första fyllnad stämmer med hur ofta den är rätt. Skriver utdata/Malt/runlm_ifyllning.json.
    .venv/bin/python -m scripts.runlm_restore_test [--folds 0 1 2 3 4]"""
import argparse
import json
import os
import random
import re
import sys
import time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.runlm import (INFL_FORM, by_object, print_by_object, stone_divider_rate, Model, carved_groups, context, decode, edda_tokens,  # noqa: E402
                       ending_alternations, inflection_gap, is_runes, key, load_rundata, norm_words, normtok, restore, runekey,
                       same_word, sections, translit_words, viking)
from src import runlm_formel as formel  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--folds", type=int, nargs="*", default=None)
ap.add_argument("--lam_name", type=float, default=0.05)
ap.add_argument("--lam_class", type=float, default=0.0, help="vikt för ordföljd efter ordklass (0 = av)")
ap.add_argument("--lam_doc", type=float, default=0.0, help="vikt för vilka ord som står i samma inskrift (0 = av)")
ap.add_argument("--window", type=int, default=2, help="grupper på var sida om luckan; -1 = hela texten")
ap.add_argument("--char_fills", type=int, default=0, help="fyllnader föreslagna runa för runa (vokal/konsonant)")
ap.add_argument("--context_cands", action="store_true", help="kandidatord vägs efter orden före och efter luckan")
ap.add_argument("--name_cands", type=int, default=0, help="namn ur namnled som passar de bevarade runorna")
ap.add_argument("--adapt", type=float, default=0.0, help="stenens egen stavning ur resten av texten (styrka)")
ap.add_argument("--n_cands", type=int, default=60)
ap.add_argument("--var_cands", type=int, default=0, help="toleransvarianternas egen kvot (0 = av; textmodel-20-kandidat)")
ap.add_argument("--tolerance", type=float, default=0.0, help="toleranslagret: straff per stavningsregel (0 = av; textmodel-19-kandidat)")
ap.add_argument("--trigram", action="store_true", help="kandidaterna bedöms också efter följder om tre ord")
ap.add_argument("--cache", type=float, default=0.0, help="ord som redan står på stenen (vikt)")
ap.add_argument("--area_lm", action="store_true", help="ordföljd efter trakt (formler per landskap)")
ap.add_argument("--by_word", action="store_true", help="välj ordet (summerat över stavningar), sedan stavningen")
ap.add_argument("--near", type=float, default=0.0, help="namn från stenar i närheten (vikt)")
ap.add_argument("--near_km", type=float, default=20.0)
ap.add_argument("--near_scale", type=float, default=5.0, help="km där grannstenens namn väger hälften (plan fe998288)")
ap.add_argument("--trace", default="none", choices=["none", "halv", "tredjedel", "blandad"],
                help="vad som syns av de dolda runorna (data/rune_traces.json): halva runan, en tredjedel, eller blandat "
                     "(för varje runa lika ofta inget, en tredjedel eller hälften)")
ap.add_argument("--trace_noise", type=float, default=0.0,
                help="andelen spår som är feltolkade: spåret kommer då från en annan runa än den rätta")
ap.add_argument("--trace_eps", type=float, default=0.0, help="mjuka spår: en runa som strider mot spåret kostar så här mycket")
ap.add_argument("--contexts", action="store_true", help="stavning per epok, trakt, landskap och ristare (steg 3)")
ap.add_argument("--ctx", default="none", choices=["none", "region", "carver"],
                help="stenens plats i stavningsträdet: ingen, till och med landskapet, eller ända till ristaren")
ap.add_argument("--carver_names", type=float, default=0.0, help="namn från ristarens andra stenar (vikt)")
ap.add_argument("--only_carver", action="store_true", help="bara stenar med känd ristare (samma luckor som annars)")
ap.add_argument("--own_d", action="store_true", help="ristarens egen andel markerade ordgränser (stone_divider_rate)")
ap.add_argument("--hard", action="store_true", help="bara ord som inte är bland de 50 vanligaste (formelord)")
ap.add_argument("--lit", type=float, default=0.0, help="litteraturens ordlista (data/cache/literature/lexikon/litteratur.json), vikt (0 = av; textmodel-22-kandidat)")
ap.add_argument("--lex", type=float, default=0.0, help="Zoëgas uppslagsord (lexikon.json), vikt (0 = av)")
ap.add_argument("--names_lit", action="store_true", help="Petersons runnamn (namn.json) i namnmodellen; namn vars belägg citerar en provsten utesluts i det vecket")
ap.add_argument("--infl", type=float, default=0.0, help="böjningslagret: vikt λ_böj (0 = av; textmodel-24-kandidat, "
                                                        "analysplaner/2026-11-27-bojningsmodellen-tm24.md)")
ap.add_argument("--infl_min", type=float, default=0.05, help="böjningslagret: tröskel för P(ändelse′ | ändelse)")
ap.add_argument("--infl_mu", type=float, default=0.0, help="böjningslagret: vikt μ för teckenmodellen (ordning 5) över formerna (0 = av)")
ap.add_argument("--infl_smooth", default="all", choices=["all", "observed"],
                help="utjämningen av P(ändelse′ | ändelse): över alla ändelser i tabellen eller bara de sedda")
ap.add_argument("--max_stones", type=int, default=0, help="bara så många provstenar per veck (snabbprov; 0 = alla)")
ap.add_argument("--sigs", nargs="*", default=None, help="bara dessa provstenar (snabbprov); luckorna dras ändå för alla, "
                                                         "så att de valda stenarnas luckor blir desamma som i hela provet")
ap.add_argument("--formel", default=None, choices=sorted(formel.FEATURES),
                help="formelmodellen: omrangordning av appens tio bästa ord med platsen i formeln (pos), kongruensen "
                     "(agree) eller båda (av som standard; textmodel-25-kandidat, analysplaner/2026-11-28-formelmodellen-tm25.md)")
ap.add_argument("--formel_l2", type=float, default=1.0, help="formelmodellen: L2-straffet λ (mot appens rangordning)")
ap.add_argument("--formel_groups", type=int, default=4, help="formelmodellen: grupper av träningsstenar med simulerade luckor "
                                                                "(varje grupp hålls utanför sin egen inre modell)")
ap.add_argument("--formel_sim", type=int, default=40, help="formelmodellen: stenar per grupp")
ap.add_argument("--formel_cache", default=None, help="formelmodellen: fil med luckornas indata (appens förslag, läsningen); "
                                                     "finns den används den i stället för att köra modellen, annars skrivs den")
ap.add_argument("--tm26_fixes", action="store_true",
                help="textmodel-26: ren lemma_of + fixade kandidatkontexter i restore (av som standard)")
ap.add_argument("--clean_lemma", action="store_true", help="textmodel-26: enbart ren lemma_of")
ap.add_argument("--fix_cands", action="store_true", help="textmodel-26: enbart fixade kandidatkontexter i restore")
ap.add_argument("--out", default=None)
# imported (scripts.runlm_documented_test --formel uses its simulated gaps): the defaults, set by the importer;
# the run itself (below) only as a script
args = ap.parse_args() if __name__ == "__main__" else ap.parse_args([])

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MALT = "DR NOR1988;5"
V = [r for r in load_rundata() if viking(r) and r.get("transliteration") and r.get("normalization") and r["signum"] != MALT]
ET = edda_tokens()
LEXDIR = os.path.join(ROOT, "data/cache/literature/lexikon")
LIT = json.load(open(os.path.join(LEXDIR, "litteratur.json"))) if args.lit else None
LEX = json.load(open(os.path.join(LEXDIR, "lexikon.json"))) if args.lex else None
NAMES_LIT = json.load(open(os.path.join(LEXDIR, "namn.json"))) if args.names_lit else []


def gold(r):
    T = sections(r["transliteration"]); N = dict(sections(r["normalization"]))
    if any(lab not in N for lab, _ in T):
        return None
    ws = []
    for lab, t in T:
        a, b = translit_words(t), norm_words(N[lab])
        if len(a) != len(b):
            return None
        ws.extend((runekey(x), normtok(y)) for x, y in zip(a, b, strict=False))
    if not ws or not all(is_runes(x.lower()) for x, _ in ws):
        return None
    groups = [runekey(g) for g in carved_groups(r["transliteration"])]
    if "".join(groups) != "".join(x for x, _ in ws):
        return None
    out, pos = [], 0
    for x, y in ws:
        out.append((pos, pos + len(x), x, y)); pos += len(x)
    return groups, out


cands = [(r, gold(r)) for r in V]
# --hard: only words that are not among the 50 most common (formula words), the kind of gap the editors leave open
FORMULA = set()
if args.hard:
    _fq = Counter(key(normtok(b)) for r in V for _, p in sections(r["normalization"]) for b in norm_words(p))
    FORMULA = {k for k, _ in _fq.most_common(50)}
cands = [(r, g) for r, g in cands if g and len(g[1]) >= 4]
random.Random(2026).shuffle(cands)
K = 5
folds = args.folds if args.folds is not None else list(range(K))
rng = random.Random(15)
trace_rng = random.Random(16)  # its own generator, so that the same runes are hidden with and without traces
TRACES = json.load(open(os.path.join(ROOT, "data", "rune_traces.json")))["allowed"]
HALVES = ["övre halvan", "nedre halvan", "vänster om staven", "höger om staven"]
THIRDS = ["övre tredjedelen", "mellersta tredjedelen", "nedre tredjedelen"]


def words_of(res, wd, gword, k=6, model=None, nd=6, fills=False):
    """[(word, probability, right)] for the k most probable words of a gap, summed over their fillings by lemma
    (fills: also the best filling that gives the word)."""
    model = model or m
    tot, show, best = {}, {}, {}
    for f, q in res:
        w = wd.get(f)
        if not w or w == "<unk>":
            continue
        lm = model.lemma_base(w)  # the training forms' lemmas: a form the inflection layer made is a word of its own here
        tot[lm] = tot.get(lm, 0.0) + q
        show.setdefault(lm, w)
        best.setdefault(lm, f)
    gl = model.lemma_base(normtok(gword))
    return [(show[lm], round(p, nd), lm == gl) + ((best[lm],) if fills else ())
            for lm, p in sorted(tot.items(), key=lambda kv: -kv[1])[:k]]


def trace(runes, trace_rng=trace_rng):
    """For each hidden rune the runes that its simulated visible remains allow (None: nothing visible)."""
    out = []
    for ch in runes:
        mode = args.trace if args.trace != "blandad" else trace_rng.choice(["inget", "tredjedel", "halv"])
        region = (trace_rng.choice(HALVES) if mode == "halv" else trace_rng.choice(THIRDS) if mode == "tredjedel"
                  else None)
        if region and ch in TRACES and args.trace_noise and trace_rng.random() < args.trace_noise:
            ch = trace_rng.choice([c for c in "fuþorkhniastbmlR" if c != ch])  # a misread trace: another rune's remains
        out.append(TRACES[ch][region] if (region and ch in TRACES) else None)
    return out


def locate(groups, start, end):
    """(group index, first, last + 1) of a stretch of the text, or None if it crosses a divider."""
    pos = 0
    for gi, g in enumerate(groups):
        if pos <= start and end <= pos + len(g):
            return gi, start - pos, end - pos
        pos += len(g)
    return None


def draw(groups, gw, rng, trace_rng):
    """The gaps of one stone: [(kind, group index, first, last + 1, hidden runes, hidden word, traces)]. Only the
    stone's text and the two generators decide them, so they are the same whatever is run on them."""
    out = []
    for kind in ("inne i ord", "helt ord"):
        if kind == "inne i ord":
            words = [w for w in gw if w[1] - w[0] >= 3 and not (args.hard and key(normtok(w[3])) in FORMULA)]
            if not words:
                continue
            i, j, runes, gword = rng.choice(words)
            n = rng.randint(1, min(4, j - i - 1))
            a = i + rng.randint(0, j - i - n)
            span = (a, a + n)
        else:
            words = [w for w in gw if 2 <= w[1] - w[0] <= 6 and not (args.hard and key(normtok(w[3])) in FORMULA)]
            if not words:
                continue
            i, j, runes, gword = rng.choice(words)
            span = (i, j)
        loc = locate(groups, *span)
        if loc is None:
            continue
        gi, g0, g1 = loc
        truth = groups[gi][g0:g1]
        allowed = trace(truth, trace_rng) if args.trace != "none" else None
        out.append((kind, gi, g0, g1, truth, gword, allowed))
    return out


def fill_gap(m, r, groups, kind, gi, g0, g1, truth, gword, allowed, infl, formel_inputs=False):
    """One masked gap filled by the model m: the row of the output (None when the stone is left out)."""
    tforms, tkeys, tends = infl
    masked = list(groups)
    masked[gi] = groups[gi][:g0] + "?" * (g1 - g0) + groups[gi][g1:]
    cpath = context(r)
    carver = cpath[5]
    if args.only_carver and not carver:  # the same gaps are drawn either way; only stones with a carver are filled
        return None
    ctx = m.ctx(cpath if args.ctx == "carver" else cpath[:5]) if (args.contexts and args.ctx != "none") else None
    wd = {}
    dr = stone_divider_rate(m, masked) if args.own_d else None
    res = restore(m, masked, (gi, g0, g1), words=wd, div_rate=dr, window=None if args.window < 0 else args.window,
                  use_doc=args.lam_doc > 0, char_fills=args.char_fills, context_cands=args.context_cands,
                  name_cands=args.name_cands, var_cands=args.var_cands, adapt=args.adapt, n_cands=args.n_cands, trigram=args.trigram,
                  cache=args.cache, area=context(r)[3] if args.area_lm else None, by_word=args.by_word,
                  site=(float(r["lat"]), float(r["lon"])) if (args.near and r.get("lat") is not None) else None,
                  near_km=args.near_km, lam_near=args.near, allowed=allowed, ctx=ctx,
                  carver=carver, lam_carver=args.carver_names, trace_eps=args.trace_eps,
                  fix_cands=bool(args.tm26_fixes or args.fix_cands))
    fills = [f for f, _ in res]
    p = dict(res)
    # the word read at the gap with the best filling: is it the right word, whatever its spelling?
    word_ok, w_, path, ix = False, None, [], None
    if fills:
        filled = list(groups)
        filled[gi] = groups[gi][:g0] + fills[0] + groups[gi][g1:]
        _, path, _, _ = decode(m, filled, d=dr)
        at = sum(len(x) for x in groups[:gi]) + g0
        ix = next((i_ for i_, (a_, b_, w, _) in enumerate(path) if a_ <= at < b_), None)
        w_ = path[ix][2] if ix is not None else None
        word_ok = bool(w_) and w_ != "<unk>" and m.lemma_base(w_) == m.lemma_base(normtok(gword))
    row = {"sig": r["signum"], "kind": kind, "n": g1 - g0, "truth": truth, "top": fills[0] if fills else None,
           "p_top": res[0][1] if res else 0.0, "rank": fills.index(truth) + 1 if truth in fills else None,
           "p_truth": p.get(truth, 0.0), "word_ok": word_ok, "gold_word": normtok(gword),
           "dist": [(f, round(q, 6)) for f, q in res[:10]], "word": w_,
           "is_name": normtok(gword) in {normtok(x) for x in re.findall(r'"(\w+)', r.get("normalization") or "")},
           "allowed": allowed, "carver": carver,
           "carver_kind": next((c["kind"] for c in (r.get("carvers") or [])
                                if isinstance(c, dict) and c.get("name") == carver), None),
           "p_word": (sum(q for f, q in res if wd.get(f) and wd.get(fills[0]) and
                          m.lemma(wd[f]) == m.lemma(wd[fills[0]])) if fills else 0.0),
           # the gap's words over all its fillings (by lemma), best first, and whether each is the hidden word
           "words": words_of(res, wd, gword, model=m),
           # böjningslucka: the hidden word is not a training form of this fold, but its lemma or stem is
           "infl_gap": inflection_gap(normtok(gword), tforms, tkeys, tends),
           # the inflection layer: is the hidden word one of its forms, did a filling give it, is the
           # word read one of its forms
           "gold_infl_form": normtok(gword) in m.infl_src,
           "reached": any(w and w != "<unk>" and key(w) == key(normtok(gword)) for w in wd.values()),
           "word_infl": bool(w_) and w_ in m.infl_src}
    if formel_inputs:  # the formula model's inputs: the app's ten best words and the reading of the rest of the text
        row["words10"] = [list(x) for x in words_of(res, wd, gword, k=formel.TOP, model=m, nd=12, fills=True)]
        row["ctx"] = [[w, round(q, 4)] for _, _, w, q in path] if ix is not None else []
        row["gap_ix"] = ix if ix is not None else 0
    return row


def make_model(train, held):
    """The model of a fold (or of a group of simulated gaps), trained on `train`; held: the stones kept out."""
    hnorm = {re.sub(r"\s+", "", s) for s in held}
    xnames = [n["name"] for n in NAMES_LIT if not any(re.sub(r"\s+", "", x) in hnorm for x in n["signa"])]  # no name whose entry cites a held-out stone
    mm = Model(train, edda_tokens=ET, aligned=True, lam_name=args.lam_name, lam_class=args.lam_class, tolerance=args.tolerance,
               lam_doc=args.lam_doc, area_lm=args.area_lm, lit_tokens=LIT, lam_lit=args.lit, lex_words=LEX, lam_lex=args.lex, extra_names=xnames,
               lam_infl=args.infl, infl_min=args.infl_min, infl_mu=args.infl_mu, infl_smooth=args.infl_smooth,
               clean_lemma=bool(args.tm26_fixes or args.clean_lemma),
               **(dict(contexts=True, alpha=100.0, kappa_e=50.0, lm_beta=200.0) if args.contexts else {}))
    mm.near_scale = args.near_scale
    return mm


def infl_sets(mm):
    # böjningsluckor (tm24's main measure), from this fold's training forms whether the layer is on or not
    tforms = {w for w in mm.uni if INFL_FORM.fullmatch(w)}
    tkeys = {key(w) for w in tforms} | {mm.lemma_base(w) for w in tforms}
    return tforms, tkeys, sorted(ending_alternations(tforms, mm.lemma_base)[0])


if __name__ == "__main__":
    # the formula model's inputs can be kept and reused: only the reranking differs between its settings
    CACHE_SKIP = {"formel", "formel_l2", "out", "formel_cache"}
    SIGNATURE = {a_: v_ for a_, v_ in sorted(vars(args).items()) if a_ not in CACHE_SKIP}
    cached = None
    if args.formel and args.formel_cache and os.path.exists(args.formel_cache):
        cached = json.load(open(args.formel_cache))
        if cached["signature"] != SIGNATURE:
            sys.exit(f"{args.formel_cache} gjordes med andra flaggor: {cached['signature']} – ta bort filen eller ändra flaggorna")
        print(f"formelmodellen: luckornas indata ur {args.formel_cache}", file=sys.stderr, flush=True)

    rows = []
    INFL_STATS = {}
    FORMEL = {}
    CACHE = {"signature": SIGNATURE, "folds": {}}
    t0 = time.time()
    for k in folds:
        test = cands[k::K]
        tset = {r["signum"] for r, _ in test}
        train_recs = [r for r in V if r["signum"] not in tset]
        if cached is not None:
            fold_rows, sim_rows, sgroups = (cached["folds"][str(k)][x] for x in ("rows", "sim", "groups"))
        else:
            m = make_model(train_recs, tset)
            infl = infl_sets(m)
            if args.infl:
                INFL_STATS[k] = m.infl_stats
                print(f"veck {k}: böjningslagret {m.infl_stats}", file=sys.stderr, flush=True)
            fold_rows = []
            for i_, (r, (groups, gw)) in enumerate(test[:args.max_stones] if args.max_stones else test, 1):
                if i_ == 1 or i_ % 10 == 0 or i_ == len(test):  # progress: the fold runs for hours and wrote nothing until done (tm21)
                    print(f"veck {k}: sten {i_} av {len(test)} ({r['signum']}), {time.time() - t0:.0f} s", file=sys.stderr, flush=True)
                gaps = draw(groups, gw, rng, trace_rng)
                if args.sigs is not None and r["signum"] not in args.sigs:
                    continue  # its gaps are drawn all the same, so that the chosen stones get the gaps of the whole run
                for gap in gaps:
                    row = fill_gap(m, r, groups, *gap, infl, formel_inputs=bool(args.formel))
                    if row is not None:
                        fold_rows.append(row)
            sim_rows, sgroups = [], []
            if args.formel:
                # simulated gaps in the fold's training stones, for the reranker's weights: each group of stones is kept
                # out of its own model (as the test stones are), the gaps are drawn as in the test with their own
                # generators; nothing from the test stones (they are neither in the groups nor in any model here)
                del m
                m = None
                train_c = [(r, g) for r, g in cands if r["signum"] not in tset]
                sgroups = formel.sim_groups([r["signum"] for r, _ in train_c], args.formel_groups, args.formel_sim, seed=2500 + k)
                by_sig = dict((r["signum"], (r, g)) for r, g in train_c)
                for gi_, sigs in enumerate(sgroups):
                    held = set(sigs)
                    assert not held & tset
                    mi = make_model([r for r in train_recs if r["signum"] not in held], tset | held)
                    infl_i = infl_sets(mi)
                    srng, strng = random.Random(2600 + 10 * k + gi_), random.Random(2700 + 10 * k + gi_)
                    for i_, sg in enumerate(sigs, 1):
                        r, (groups, gw) = by_sig[sg]
                        if i_ == 1 or i_ % 10 == 0:
                            print(f"veck {k}: simulerade luckor, grupp {gi_ + 1} av {len(sgroups)}, sten {i_} av {len(sigs)}, "
                                  f"{time.time() - t0:.0f} s", file=sys.stderr, flush=True)
                        for gap in draw(groups, gw, srng, strng):
                            row = fill_gap(mi, r, groups, *gap, infl_i, formel_inputs=True)
                            if row is not None:
                                sim_rows.append({x: row[x] for x in ("sig", "kind", "n", "gold_word", "is_name", "word", "word_ok",
                                                                     "p_word", "words10", "ctx", "gap_ix")} | {"grp": gi_})
                    del mi
            CACHE["folds"][str(k)] = {"rows": fold_rows, "sim": sim_rows, "groups": sgroups}
        if args.formel:
            FORMEL[k] = formel.rerank_fold(fold_rows, sim_rows, train_recs, sgroups, args.formel, args.formel_l2, same_word)
            ch = [x for x in fold_rows if x["formel_changed"]]
            print(f"veck {k}: formelmodellen β {FORMEL[k]['beta']} ur {FORMEL[k]['n_sim_reachable']} nåbara simulerade luckor "
                  f"(av {FORMEL[k]['n_sim']}); valet ändrat i {len(ch)} luckor: vunna {sum(x['word_ok_formel'] and not x['word_ok'] for x in ch)}, "
                  f"förlorade {sum(x['word_ok'] and not x['word_ok_formel'] for x in ch)}", file=sys.stderr, flush=True)
        rows.extend(fold_rows)
        print(f"del {k + 1} klar efter {time.time() - t0:.0f} s; {len(rows)} luckor", flush=True)

    if args.formel and args.formel_cache and cached is None:
        for f_ in CACHE["folds"].values():  # the inputs only: the reranker's fields are made anew from them
            f_["rows"] = [{x: v_ for x, v_ in row.items() if x not in formel.OUTPUT_FIELDS} for row in f_["rows"]]
        json.dump(CACHE, open(args.formel_cache, "w"), ensure_ascii=False)

    out = {"n": len(rows), "infl": {"lam": args.infl, "min": args.infl_min, "mu": args.infl_mu, "smooth": args.infl_smooth,
                                     "stats": INFL_STATS}, "args": vars(args)}
    if args.formel:
        out["formel"] = {"features": args.formel, "l2": args.formel_l2, "groups": args.formel_groups, "per_group": args.formel_sim,
                         "cache": args.formel_cache, "per_veck": FORMEL,
                         "plan": "analysplaner/2026-11-28-formelmodellen-tm25.md (sha eb6d6962)"}
    for kind in ("inne i ord", "helt ord"):
        xs = [x for x in rows if x["kind"] == kind]
        by_n = {}
        for n in sorted({x["n"] for x in xs}):
            ys = [x for x in xs if x["n"] == n]
            by_n[n] = {"n": len(ys), "top1": sum(x["rank"] == 1 for x in ys) / len(ys),
                       "top3": sum(1 for x in ys if x["rank"] and x["rank"] <= 3) / len(ys)}
        rel = []
        for lo, hi in ((0, 0.5), (0.5, 0.8), (0.8, 0.95), (0.95, 1.01)):
            ys = [x for x in xs if lo <= x["p_top"] < hi]
            rel.append({"lo": lo, "hi": min(hi, 1), "n": len(ys), "p": sum(x["p_top"] for x in ys) / max(1, len(ys)),
                        "acc": sum(x["rank"] == 1 for x in ys) / max(1, len(ys))})
        out[kind] = {"n": len(xs), "word": sum(x["word_ok"] for x in xs) / max(1, len(xs)),
                     "top1": sum(x["rank"] == 1 for x in xs) / max(1, len(xs)),
                     "top3": sum(1 for x in xs if x["rank"] and x["rank"] <= 3) / max(1, len(xs)),
                     "missing": sum(1 for x in xs if x["rank"] is None) / max(1, len(xs)), "by_n": by_n, "reliability": rel}
        print(f"[{kind}] {len(xs)} luckor: rätt ord {out[kind]['word']:.1%}; rätt runor {out[kind]['top1']:.1%}, bland tre första {out[kind]['top3']:.1%}, "
              f"rätt fyllnad saknas bland kandidaterna {out[kind]['missing']:.1%}")
        print("   efter antal runor:", {n: f"{v['top1']:.0%}/{v['top3']:.0%} (n={v['n']})" for n, v in by_n.items()})
        print("   säkerhet → träff:", [(f"{c['p']:.2f}", f"{c['acc']:.2f}", c["n"]) for c in rel])
        relw = []
        for lo, hi in ((0, 0.5), (0.5, 0.8), (0.8, 0.95), (0.95, 1.01)):
            ys = [x for x in xs if lo <= x.get("p_word", 0) < hi]
            relw.append({"lo": lo, "hi": min(hi, 1), "n": len(ys), "p": sum(x["p_word"] for x in ys) / max(1, len(ys)),
                         "acc": sum(x["word_ok"] for x in ys) / max(1, len(ys))})
        out[kind]["reliability_word"] = relw
        out[kind]["by_object"] = by_object(xs, lambda x: x["sig"], {
            "word": lambda ys: sum(y["word_ok"] for y in ys) / len(ys), "top1": lambda ys: sum(y["rank"] == 1 for y in ys) / len(ys)}, recs=V)
        print_by_object(f"   [{kind}]", out[kind]["by_object"])
        print("   ordets säkerhet → rätt ord:", [(f"{c['p']:.2f}", f"{c['acc']:.2f}", c["n"]) for c in relw])
    out["rows"] = rows
    json.dump(out, open(args.out or os.path.join(ROOT, "utdata", "Malt", "runlm_ifyllning.json"), "w"), ensure_ascii=False, indent=1)
