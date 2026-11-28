"""Dokumenterade luckor: ett prov med verkligt facit på verklig skada (planens steg 2, 2026-10-17).

Runor inom hakparentes i Rundatas translitterering är förlorade på stenen men kända från äldre avbildningar. För den som
läser stenen i dag är de luckor, och svaret är dokumenterat, inte gissat av en utgivare. De har fallit bort av fysiska
skäl, inte valts ut för att de är svåra, så provet mäter modellen på skador som de verkliga. Varje sådan följd av 1–4
runor inne i ett ord (utan osäkra runor inom parentes) görs till en lucka, alla på stenen samtidigt, och stenen läses som
i appen (scripts/luckprov.read_stone: modellen för stenens del, panelens inställningar). Facit är de dokumenterade
runorna, och ordet jämförs med Rundatas normalisering. Procenten kalibreras som i panelen (textmodel.calibrate_gap).
Allt redovisas efter föremål, runstenar först.
    .venv/bin/python -m scripts.runlm_documented_test --fold 0 [--out utdata/runlm_forfining/dokumenterade_f0.json]
    .venv/bin/python -m scripts.runlm_documented_test --summary utdata/runlm_forfining/dokumenterade

Formelmodellen (textmodel-25-kandidat, analysplaner/2026-11-28-formelmodellen-tm25.md, sha eb6d6962), av som standard:
--formel pos|agree|both [--formel_l2 1] omrangordnar appens tio bästa ord i varje lucka med samma omrangordning som
scripts/runlm_restore_test.py --formel, och vikterna skattas på samma sätt: simulerade luckor (maskeringsprovets
dragning och appens flaggor, FORMEL_APP) i grupper av delens träningsstenar, varje grupp utanför sin egen modell.
Delens träningsstenar är de som appens modell för delen lärde sig av (textmodel.fold_of ≠ delen): inget från delens
egna stenar används (läckspärr). Valet följer sedan appen: de omrangordnade sannolikheterna (gånger de tios andel)
ersätter de tios, och textmodel.calibrate_words väljer ordet och ger procenten (fälten *_formel). Valet direkt efter
omrangordningen, som i maskeringsprovet, står i *_formel_q. Appens egna fält är desamma som utan flaggan.
    .venv/bin/python -m scripts.runlm_documented_test --fold 0 --own_d --formel both --formel_l2 1 \
        --formel_cache utdata/runlm_forfining/tm25/dok5_sim_f0.json --out utdata/runlm_forfining/tm25/dok5_formel_f0.json
    .venv/bin/python -m scripts.runlm_documented_test --summary_formel utdata/runlm_forfining/tm25/dok5_formel"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import scripts.runlm_gaps as G  # noqa: E402
from scripts.luckprov import read_stone  # noqa: E402
from src import runlm as rl  # noqa: E402
from src import textmodel as tm  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRACKET = re.compile(r"\[([^\]\[]*)\]")


def documented(translit: str) -> tuple[str, int]:
    """The transliteration with each documented run of 1–4 runes inside a word written as lost ('-'), the other
    brackets removed (their runes are read as usual); and how many runs were made lost."""
    n = 0

    def word(w):
        nonlocal n
        outside = re.sub(r"[\[\]()^?.\-]", "", BRACKET.sub("", w))

        def rep(m):
            nonlocal n
            inner = m.group(1)
            if re.fullmatch(r"[a-zþæøRåäöy]{1,4}", inner) and len(outside) >= 2:
                n += 1
                return "-" * len(inner)
            return inner
        return BRACKET.sub(rep, w)
    out = re.sub(r"[^\s:÷'·×+|¶]+", lambda m: word(m.group(0)), translit)
    return out, n


def groups_of(translit: str, lab_ok) -> list[list[str]]:
    """The carved groups of each section, as scripts.runlm_gaps.gaps_of builds them ('-' as '?')."""
    out = []
    for lab, t in rl.sections(translit):
        if not lab_ok(lab):
            continue
        gs = []
        for g in re.split(rl.DIV, rl.clean_translit(t)):
            g = rl.runekey(re.sub(r"\s+", "", g)).replace("-", "?")
            gs.extend(p for p in re.split(r"[^a-zþðæøåöäąR?]+", g) if p)
        out.append(gs)
    return out


def items_for(r):
    """[(groups, gap, carved word, Rundata token, documented runes)] for the stone's documented runs."""
    t2, n = documented(r["transliteration"])
    if not n:
        return []
    r2 = dict(r, transliteration=t2)
    full = BRACKET.sub(lambda m: m.group(1), r["transliteration"])  # the text as read before the loss
    N = dict(rl.sections(r["normalization"]))
    truth_groups = {tuple(g2): g3 for g2, g3 in zip(groups_of(t2, lambda lab: lab in N), groups_of(full, lambda lab: lab in N), strict=False)}
    out = []
    for groups, gap, w, tok in G.gaps_of(r2):
        g3 = truth_groups.get(tuple(groups))
        if g3 is None or len(g3) != len(groups):
            continue
        truth = g3[gap[0]][gap[1]:gap[2]]
        if "?" in truth or not truth:  # a rune lost before any drawing: not documented
            continue
        out.append((groups, gap, w, tok, truth))
    return out


# the app's settings in the masking test (utdata/runlm_forfining/tm25/tm25_kor_prov.sh, APP): the simulated gaps for the
# formula model's weights are filled with them, as in scripts/runlm_restore_test.py --formel
FORMEL_APP = ["--contexts", "--lam_class", "0.2", "--tolerance", "0.02", "--window", "-1", "--char_fills", "15",
              "--context_cands", "--n_cands", "100", "--by_word", "--near", "0.1", "--near_km", "10", "--own_d",
              "--name_cands", "40"]
FORMEL_PLAN = "analysplaner/2026-11-28-formelmodellen-tm25.md (sha eb6d6962)"


def formel_sim(fold: int, n_groups: int, per: int, cache: str | None):
    """The simulated gaps for the formula model's weights in part `fold`, made as in scripts/runlm_restore_test.py
    --formel (sim_groups, make_model, draw, fill_gap with the app's flags), but from the stones the app's model for the
    part learned from (textmodel.fold_of ≠ fold). Returns (training records, groups, simulated rows); kept in `cache`."""
    import random

    import scripts.runlm_restore_test as RT
    from src import runlm_formel as formel
    RT.args = RT.ap.parse_args(FORMEL_APP)
    train_recs = [r for r in RT.V if tm.fold_of(r["signum"]) != fold]
    test_sigs = {r["signum"] for r in tm._records()["V"] if tm.fold_of(r["signum"]) == fold}
    sig = {"fold": fold, "app": FORMEL_APP, "groups": n_groups, "per_group": per, "plan": FORMEL_PLAN}
    if cache and os.path.exists(cache):
        c = json.load(open(cache))
        if c["signature"] != sig:
            sys.exit(f"{cache} gjordes med andra inställningar: {c['signature']} – ta bort filen")
        print(f"del {fold}: simulerade luckor ur {cache}", flush=True)
        return train_recs, test_sigs, c["groups"], c["sim"]
    train_c = [(r, g) for r, g in RT.cands if tm.fold_of(r["signum"]) != fold]
    groups = formel.sim_groups([r["signum"] for r, _ in train_c], n_groups, per, seed=2500 + fold)
    by_sig = {r["signum"]: (r, g) for r, g in train_c}
    sim = []
    for gi, sigs in enumerate(groups):
        held = set(sigs)
        assert not held & test_sigs, "en provsten bland de simulerade luckorna"
        mi = RT.make_model([r for r in train_recs if r["signum"] not in held], test_sigs | held)
        infl_i = RT.infl_sets(mi)
        srng, strng = random.Random(2600 + 10 * fold + gi), random.Random(2700 + 10 * fold + gi)
        for i_, sg in enumerate(sigs, 1):
            r, (groups_, gw) = by_sig[sg]
            if i_ == 1 or i_ % 10 == 0:
                print(f"del {fold}: simulerade luckor, grupp {gi + 1} av {len(groups)}, sten {i_} av {len(sigs)}", flush=True)
            for gap in RT.draw(groups_, gw, srng, strng):
                row = RT.fill_gap(mi, r, groups_, *gap, infl_i, formel_inputs=True)
                if row is not None:
                    sim.append({x: row[x] for x in ("sig", "kind", "n", "gold_word", "is_name", "word", "word_ok", "p_word",
                                                    "words10", "ctx", "gap_ix")} | {"grp": gi})
        del mi
    if cache:
        json.dump({"signature": sig, "groups": groups, "sim": sim}, open(cache, "w"), ensure_ascii=False)
    return train_recs, test_sigs, groups, sim


def formel_fields(x, gold, counts, beta, G, GL):
    """The formula model on one documented gap (x: a row with the read_stone fields words_full, n_lost_span, ctx,
    gap_ix): the app's ten best words reranked as in the masking test, then the app's choice and percentage
    (calibrate_words) on the reranked distribution. Also the choice straight after the reranking (_q), and the check that
    the weights β₀ = (1, 0, 0) give the app's own choice (beta0_same)."""
    import numpy as np

    from src import runlm_formel as formel
    words, n_lost = x.pop("words_full"), x.pop("n_lost_span")
    ctx, gi = x.pop("ctx"), x.pop("gap_ix")
    ok = lambda w: bool(gold and w and w != "<unk>" and rl.same_word(w.lstrip("§"), gold))  # noqa: E731
    items = [(w, p) for w, p in sorted(words.items(), key=lambda kv: -kv[1]) if w and w != "<unk>"][:formel.TOP]
    x["words10"] = [[w, round(p, 12), ok(w)] for w, p in items]
    x["reachable"] = any(ok(w) for w, _ in items)

    def choose(q):
        d2 = dict(words)
        s = sum(p for _, p in items)
        for (w, _), qi in zip(items, q, strict=False):
            d2[w] = float(qi) * s
        cd = tm.calibrate_words(d2, n_lost, GL) if GL else None
        w = (max(cd, key=cd.get) if cd else max(d2, key=d2.get)) if d2 else None
        return w, (None if (not w or w == "<unk>") else (cd[w] if cd else d2[w])), cd, d2, s

    if not items:  # nothing to rerank: the app's choice stands
        x.update({"word_formel": x["word"], "p_formel": x["p"], "word_ok_formel": x["word_ok"], "formel_changed": False,
                  "word_formel_q": x["word"], "word_ok_formel_q": x["word_ok"], "p_formel_q": x["p"], "p_formel_q_gap": x["p"],
                  "p_word_formel": None, "p_word_formel_renorm": None, "p_gap_app": None, "formel_probs": [],
                  "beta0_same": True})
        return x
    X = counts.features(items, ctx, gi)
    q = formel.rerank_probs(X, beta)
    w_f, p_f, cd, d2, s = choose(q)
    j = int(np.argmax(q))
    w_q = items[j][0]
    w_0 = choose(formel.rerank_probs(X, formel.BETA0))[0]
    p_app_raw = words.get(x["word"]) if x["word"] else None
    x.update({"word_formel": w_f, "p_formel": None if p_f is None else round(p_f, 4), "word_ok_formel": ok(w_f),
              "formel_changed": w_f != x["word"],
              "word_formel_q": w_q, "word_ok_formel_q": ok(w_q),
              "p_formel_q": round(cd[w_q], 4) if cd else round(d2[w_q], 4),
              # as in tm25_jamfor.py: calibrate_gap on the reranked probability times the ten's share, and the app's
              "p_word_formel": float(q[j] * s), "p_word_formel_renorm": float(q[j]),
              "p_formel_q_gap": round(tm.calibrate_gap(float(q[j] * s), w_q, n_lost, G), 4),
              "p_gap_app": (round(tm.calibrate_gap(p_app_raw, x["word"], n_lost, G), 4)
                            if (p_app_raw and x["word"] != "<unk>") else None),
              "formel_probs": [[w, round(float(v), 6)] for (w, _), v in zip(items, q, strict=False)],
              "beta0_same": w_0 == x["word"]})
    return x


def run(fold: int, out_path: str, own_d: bool = False, name_scale: float = 1.0, formel_feats: str | None = None,
        formel_l2: float = 1.0, formel_groups: int = 4, formel_per: int = 40, formel_cache: str | None = None):
    d = tm._records()
    G_cal = d["G"]
    recs = [r for r in d["V"] if tm.fold_of(r["signum"]) == fold]
    meta = None
    if formel_feats:
        from src import runlm_formel as formel
        train_recs, test_sigs, groups, sim = formel_sim(fold, formel_groups, formel_per, formel_cache)
        assert not {r["signum"] for r in recs} - test_sigs and not test_sigs & {r["signum"] for r in train_recs}
        counts, beta, meta = formel.fit_fold(test_sigs, sim, train_recs, groups, formel_feats, formel_l2)
        meta = {"features": formel_feats, "l2": formel_l2, "groups": formel_groups, "per_group": formel_per,
                "cache": formel_cache, "app_flags_sim": FORMEL_APP, "plan": FORMEL_PLAN, **meta}
        print(f"del {fold}: formelmodellen β {meta['beta']} ur {meta['n_sim_reachable']} nåbara simulerade luckor "
              f"(av {meta['n_sim']})", flush=True)
    rows = []
    for i, r in enumerate(recs):
        its = items_for(r)
        if not its:
            continue
        by_gap = {(g[gp[0]], tuple(gp)): (g, gp, w, tok, t) for g, gp, w, tok, t in its}
        for x in read_stone(r, [(g, gp, w, tok) for g, gp, w, tok, _ in its], own_d=own_d, name_scale=name_scale,
                            formel_inputs=bool(formel_feats)):
            g, gp, w, tok, t = by_gap[(x["group"], tuple(x["gap"]))]
            gold = rl.normtok(tok.replace("[", "").replace("]", "").lstrip("…")) if tok and tok != "..." else None
            word = x["word"]
            # textmodel-17: read_stone chooses by the joint calibration and gives its percentage (p_cal)
            p = x["p_cal"] if x.get("p_cal") is not None else (tm.calibrate_gap(x["p"], word, gp[2] - gp[1], G_cal) if word else 0.0)
            if word == "<unk>":
                p = None  # an unknown word is no claim about a word (plan b18f81cd): no probability, outside the bins
            rows.append({"sig": r["signum"], "kind": rl.object_kind(r), "carved": w, "lost": gp[2] - gp[1], "truth": t,
                         "fill": x["fill"], "rune_ok": x["fill"] == t, "word": word, "gold_word": gold,
                         "word_ok": bool(gold and word and word != "<unk>" and rl.same_word(word.lstrip("§"), gold)),
                         "p": None if p is None else round(p, 4), "p_model": x["p"], "div_rate": x.get("div_rate"),
                         "alts": x.get("alts"),
                         "alts_ok": [bool(gold and w_ and w_ != "<unk>" and rl.same_word(w_.lstrip("§"), gold)) for w_, _ in x.get("alts") or []]})
            if formel_feats:
                rows[-1] = formel_fields(dict(rows[-1], words_full=x["words_full"], n_lost_span=x["n_lost_span"],
                                              ctx=x["ctx"], gap_ix=x["gap_ix"]), gold, counts, beta, G_cal, d["GL"])
        if i % 10 == 0:
            print(f"del {fold}: {i + 1} av {len(recs)} stenar, {len(rows)} luckor", flush=True)
    json.dump({"fold": fold, "rows": rows, **({"formel": meta} if meta else {})}, open(out_path, "w"), ensure_ascii=False, indent=1)
    print(f"del {fold} klar: {len(rows)} luckor", flush=True)


def summary(prefix: str):
    rows = [x for k in range(tm.K) if os.path.exists(f"{prefix}_f{k}.json") for x in json.load(open(f"{prefix}_f{k}.json"))["rows"]]
    out = {}
    for kind in rl.OBJECT_KINDS:
        xs = [x for x in rows if x["kind"] == kind]
        if not xs:
            continue
        with_gold = [x for x in xs if x["gold_word"]]
        n_unknown = sum(1 for x in with_gold if x["p"] is None)
        bins = []
        for lo, hi in ((0, .5), (.5, .8), (.8, .95), (.95, 1.01)):
            ys = [x for x in with_gold if x["p"] is not None and lo <= x["p"] < hi]
            bins.append({"lo": lo, "hi": hi, "n": len(ys), "said": sum(x["p"] for x in ys) / max(1, len(ys)),
                         "right": sum(x["word_ok"] for x in ys) / max(1, len(ys))})
        out[kind] = {"gaps": len(xs), "stones": len({x["sig"] for x in xs}), "rune_ok": sum(x["rune_ok"] for x in xs) / len(xs),
                     "word_n": len(with_gold), "unknown_words": n_unknown, "word_ok": sum(x["word_ok"] for x in with_gold) / max(1, len(with_gold)),
                     "bins": bins}
        print(f"{kind}: {len(xs)} luckor på {out[kind]['stones']} föremål; rätt runor {out[kind]['rune_ok']:.1%}; "
              f"rätt ord {out[kind]['word_ok']:.1%} (av {len(with_gold)})")
        print("   säger → rätt:", [(f"{b['said']:.2f}", f"{b['right']:.2f}", b["n"]) for b in bins])
    json.dump(out, open(prefix + "_sammanfattning.json", "w"), ensure_ascii=False, indent=1)


def summary_formel(prefix: str):
    """The app against the formula model on the documented gaps, runestones with Rundata's word (as dok5 was judged
    for textmodel-19: right words, and answers at ≥ 95 % with their errors); writes <prefix>_sammanfattning.json."""
    rows = [x for k in range(tm.K) if os.path.exists(f"{prefix}_f{k}.json") for x in json.load(open(f"{prefix}_f{k}.json"))["rows"]]
    rs = [x for x in rows if x["kind"] == "runsten" and x["gold_word"]]

    def judge(p_key, ok_key):
        hi = [x for x in rs if x[p_key] is not None and x[p_key] >= 0.95]
        return {"gaps": len(rs), "right": sum(bool(x[ok_key]) for x in rs), "sure_n": len(hi),
                "sure_errors": sum(not x[ok_key] for x in hi)}
    out = {"plan": FORMEL_PLAN, "folds": sorted({k for k in range(tm.K) if os.path.exists(f"{prefix}_f{k}.json")}),
           "app": judge("p", "word_ok"), "formel": judge("p_formel", "word_ok_formel"),
           "formel_q": judge("p_formel_q", "word_ok_formel_q"), "formel_q_gap": judge("p_formel_q_gap", "word_ok_formel_q"),
           "won": sum(bool(x["word_ok_formel"]) and not x["word_ok"] for x in rs),
           "lost": sum(bool(x["word_ok"]) and not x["word_ok_formel"] for x in rs),
           "changed": sum(bool(x["formel_changed"]) for x in rs), "reachable": sum(bool(x["reachable"]) for x in rs),
           "beta0_differs": sum(not x["beta0_same"] for x in rows)}
    out["criterion"] = {"right_min": 252, "sure_errors_max": 2,
                        "holds": out["formel"]["right"] >= 252 and out["formel"]["sure_errors"] <= 2}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    json.dump(out, open(prefix + "_sammanfattning.json", "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fold", type=int)
    ap.add_argument("--out")
    ap.add_argument("--summary")
    ap.add_argument("--own_d", action="store_true", help="the carver's own divider rate (rl.stone_divider_rate)")
    ap.add_argument("--name_scale", type=float, default=1.0, help="factor on composed names (§) while filling")
    ap.add_argument("--formel", default=None, choices=["pos", "agree", "both"],
                    help="formelmodellen: omrangordning av appens tio bästa ord (av som standard; textmodel-25-kandidat)")
    ap.add_argument("--formel_l2", type=float, default=1.0, help="formelmodellen: L2-straffet λ (mot appens rangordning)")
    ap.add_argument("--formel_groups", type=int, default=4, help="formelmodellen: grupper av träningsstenar med simulerade luckor")
    ap.add_argument("--formel_sim", type=int, default=40, help="formelmodellen: stenar per grupp")
    ap.add_argument("--formel_cache", default=None, help="formelmodellen: fil för de simulerade luckorna (finns den används den)")
    ap.add_argument("--summary_formel", help="appen mot formelmodellen över delarna (prefix för _f0.json … _f4.json)")
    a = ap.parse_args()
    if a.summary:
        summary(a.summary)
    elif a.summary_formel:
        summary_formel(a.summary_formel)
    else:
        run(a.fold, a.out or os.path.join(ROOT, "utdata", "runlm_forfining", f"dokumenterade_f{a.fold}.json"), a.own_d, a.name_scale,
            a.formel, a.formel_l2, a.formel_groups, a.formel_sim, a.formel_cache)
