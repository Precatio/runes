"""Översynen av kalibreringen inför textmodel-25 (analysplaner/2026-11-28-formelmodellen-tm25.md, sha eb6d6962: "Kalibreringen
av svaren ses över innan dess, eftersom omrangordningen ändrar sannolikheterna"). Beskrivande; ändrar ingenting i appen.

Maskeringsprovet, veck 1–4 (prov_f1–4, bara runstenar), samma luckor för båda:
- appen: tm.calibrate_gap (tm19:s gap_recal) på p_word, rätt = word_ok (som i tm25_jamfor.py);
- formelmodellen: tm.calibrate_gap på p_word_formel (omrangordnad gånger de tios andel), rätt = word_ok_formel;
- formelmodellen, enbart omnormerad: tm.calibrate_gap på p_word_formel_renorm;
- dessutom appens listkalibrering (tm.calibrate_words, gap_list, den som panelen och dok5 använder) över de tio förslagen,
  med appens sannolikheter och med de omrangordnade; valet är då ordet med högst procent, rätt enligt förslagets flagga.
För varje: intervallen 0–0,5, 0,5–0,8, 0,8–0,95, ≥ 0,95 (sagt mot rätt), ECE (tio lika breda intervall), Brier och
svaren ≥ 95 %. Kontroll av om en omskattning behövs: en logistisk omskattning (a + b · logit p) skattad på tre veck och
prövad på det fjärde, för appen och för formelmodellen; förbättrar den inte ECE och log-förlust märkbart behövs ingen.
Dokumenterade luckor (dok5_formel_f*.json, om de finns): appens procent (p) mot formelmodellens (p_formel), båda med
calibrate_words. Skriver tm25_kalibrering.json. Med RUNLM_CALIBRATION pekande på en annan kalibrering (t.ex.
tm25/runlm_calibration_tm25.json) mäts den i stället; --dok och --ut väljer dok5-körningen och utfilen.
    PYTHONPATH=. .venv/bin/python utdata/runlm_forfining/tm25/tm25_kalibrering.py [--dok dok5_formel] [--ut tm25_kalibrering.json]"""
import argparse
import json
import os
import sys

import numpy as np
from scipy.optimize import minimize

sys.path.insert(0, ".")
from src import runlm as rl  # noqa: E402
from src import textmodel as tm  # noqa: E402

T = "utdata/runlm_forfining/tm25/"
_ap = argparse.ArgumentParser()
_ap.add_argument("--dok", default="dok5_formel")
_ap.add_argument("--ut", default="tm25_kalibrering.json")
ARGS = _ap.parse_args()
BINS = ((0, .5), (.5, .8), (.8, .95), (.95, 1.01))
d = tm._records()
G, GL, BY = d["G"], d["GL"], d["by"]


def cal_gap(p, w, x):
    if not w or w == "<unk>" or p is None:
        return None
    return tm.calibrate_gap(p, w, x["n"], G, x["kind"] == "helt ord")


def cal_list(x, probs):
    """calibrate_words over the ten words (probs: their probabilities); the choice and whether it is right."""
    w10 = x.get("words10") or []
    if not w10:
        return None, None
    dist = {}
    ok = {}
    for (w, _, o, *_), p in zip(w10, probs, strict=False):
        dist[w] = dist.get(w, 0.0) + float(p)
        ok[w] = ok.get(w, False) or bool(o)
    cd = tm.calibrate_words(dist, x["n"], GL, x["kind"] == "helt ord")
    w = max(cd, key=cd.get)
    return cd[w], ok[w]


def stats(ps, oks):
    ps, oks = np.array(ps, dtype=float), np.array(oks, dtype=float)
    out = {"n": int(len(ps)), "said": round(float(ps.mean()), 4), "right": round(float(oks.mean()), 4),
           "brier": round(float(((ps - oks) ** 2).mean()), 4),
           "logloss": round(float(-(oks * np.log(np.clip(ps, 1e-6, 1)) + (1 - oks) * np.log(np.clip(1 - ps, 1e-6, 1))).mean()), 4)}
    ece = 0.0
    for i in range(10):
        lo, hi = i / 10, (i + 1) / 10 + (1e-9 if i == 9 else 0)
        m = (ps >= lo) & (ps < hi)
        if m.any():
            ece += m.sum() / len(ps) * abs(ps[m].mean() - oks[m].mean())
    out["ece"] = round(float(ece), 4)
    out["bins"] = []
    for lo, hi in BINS:
        m = (ps >= lo) & (ps < hi)
        out["bins"].append({"lo": lo, "hi": min(hi, 1), "n": int(m.sum()), "said": round(float(ps[m].mean()), 4) if m.any() else None,
                            "right": round(float(oks[m].mean()), 4) if m.any() else None, "wrong": int((m & (oks == 0)).sum())})
    return out


def platt_cv(ps, oks, folds):
    """Logistic recalibration a + b·logit(p) fitted on three folds, applied to the fourth; the recalibrated p's."""
    ps, oks, folds = np.array(ps, float), np.array(oks, float), np.array(folds)
    z = np.log(np.clip(ps, 1e-4, 1 - 1e-4) / (1 - np.clip(ps, 1e-4, 1 - 1e-4)))
    out = np.zeros_like(ps)
    coefs = {}
    for k in sorted(set(folds)):
        tr = folds != k

        def nll(ab):
            u = ab[0] + ab[1] * z[tr]
            return float(np.sum(np.logaddexp(0, u) - oks[tr] * u))
        ab = minimize(nll, np.array([0.0, 1.0]), method="L-BFGS-B").x
        coefs[int(k)] = [round(float(ab[0]), 3), round(float(ab[1]), 3)]
        out[~tr] = 1 / (1 + np.exp(-(ab[0] + ab[1] * z[~tr])))
    return out, coefs


rows = []
for k in range(1, 5):
    for x in json.load(open(T + f"prov_f{k}.json"))["rows"]:
        if rl.object_kind(BY[x["sig"]]) == "runsten":
            x["fold"] = k
            rows.append(x)

R = {"plan": "analysplaner/2026-11-28-formelmodellen-tm25.md (sha eb6d6962)", "kalibrering": os.environ.get("RUNLM_CALIBRATION")
     or "data/runlm_calibration.json", "dok": ARGS.dok, "maskering": {}, "dok5": {}}
series = {
    "app_calibrate_gap": [(cal_gap(x["p_word"], x["word"], x), x["word_ok"], x["fold"]) for x in rows],
    "formel_calibrate_gap": [(cal_gap(x["p_word_formel"], x["word_formel"], x), x["word_ok_formel"], x["fold"]) for x in rows],
    "formel_renorm_calibrate_gap": [(cal_gap(x["p_word_formel_renorm"], x["word_formel"], x), x["word_ok_formel"], x["fold"]) for x in rows],
    "app_ra": [(x["p_word"] if x["word"] and x["word"] != "<unk>" else None, x["word_ok"], x["fold"]) for x in rows],
    "formel_ra": [(x["p_word_formel"] if x["word_formel"] and x["word_formel"] != "<unk>" else None, x["word_ok_formel"], x["fold"]) for x in rows],
    "app_calibrate_words": [(*cal_list(x, [p for _, p, *_ in x.get("words10") or []]), x["fold"]) for x in rows],
    "formel_calibrate_words": [(*cal_list(x, [p * sum(q for _, q, *_ in x["words10"]) for _, p in x.get("formel_probs") or []]),
                                x["fold"]) for x in rows],
}
for name, s in series.items():
    s = [(p, o, f) for p, o, f in s if p is not None]
    st = stats([p for p, _, _ in s], [o for _, o, _ in s])
    if name.endswith("calibrate_gap") and not name.startswith("formel_renorm"):
        re_, coefs = platt_cv([p for p, _, _ in s], [o for _, o, _ in s], [f for _, _, f in s])
        st["omskattad_cv"] = {k_: v for k_, v in stats(re_, [o for _, o, _ in s]).items() if k_ != "bins"}
        st["omskattad_cv"]["sure"] = [int((re_ >= .95).sum()), int(((re_ >= .95) & (np.array([o for _, o, _ in s]) == 0)).sum())]
        st["omskattning_ab_per_veck"] = coefs
    R["maskering"][name] = st
    b = st["bins"][-1]
    print(f"{name:>28}: n {st['n']}, ECE {st['ece']}, Brier {st['brier']}, ≥95 %: {b['n']} svar, {b['wrong']} fel "
          f"(sagt {b['said']}, rätt {b['right']})" + (f"; omskattad (cv): ECE {st['omskattad_cv']['ece']}, ≥95 % {st['omskattad_cv']['sure']}"
                                                       if "omskattad_cv" in st else ""))

if all(os.path.exists(T + f"{ARGS.dok}_f{k}.json") for k in range(5)):
    dk = [x for k in range(5) for x in json.load(open(T + f"{ARGS.dok}_f{k}.json"))["rows"] if x["kind"] == "runsten" and x["gold_word"]]
    for name, pk, ok in (("app_calibrate_words", "p", "word_ok"), ("formel_calibrate_words", "p_formel", "word_ok_formel"),
                         ("formel_q_calibrate_gap", "p_formel_q_gap", "word_ok_formel_q"),
                         ("app_calibrate_gap", "p_gap_app", "word_ok")):
        s = [(x[pk], x[ok]) for x in dk if x[pk] is not None]
        st = stats([p for p, _ in s], [o for _, o in s])
        R["dok5"][name] = st
        b = st["bins"][-1]
        print(f"dok5 {name:>24}: n {st['n']}, ECE {st['ece']}, ≥95 %: {b['n']} svar, {b['wrong']} fel")
json.dump(R, open(T + ARGS.ut, "w"), ensure_ascii=False, indent=1)
