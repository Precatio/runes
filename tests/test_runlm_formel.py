"""Formelmodellen (src/runlm_formel.py, textmodel-25-kandidat, analysplaner/2026-11-28-formelmodellen-tm25.md): av som
standard (appens val står kvar), kongruensen ger plural efter två resare, och inget från provstenarna räknas."""
import math

import numpy as np
import pytest

from src import runlm_formel as F
from src.runlm import key, same_word


def _rec(signum, norm):
    return {"signum": signum, "normalization": norm}


TRAIN = ([_rec(f"P {i}", '"Þorir ok "Asa ræistu stæin þannsi æftiR "Gunnar, sun sinn.') for i in range(6)] +
         [_rec(f"S {i}", '"Þorir ræisti stæin þannsi æftiR "Gunnar, faður sinn.') for i in range(6)])
# the app's reading of a stone with two raisers; the verb is the gap (index 3)
CTX = [["þorir", 0.99], ["ok", 0.99], ["asa", 0.98], ["ræisti", 0.6], ["stæin", 0.99], ["þannsi", 0.97], ["æftiR", 0.99],
       ["gunnar", 0.9]]
W10 = [["ræisti", 0.55, False, "raisþi"], ["ræistu", 0.40, True, "raisþu"], ["ræisa", 0.05, False, "raisa"]]


def _row(words=W10, ctx=CTX, gi=3, sig="Q 1"):
    return {"sig": sig, "kind": "helt ord", "n": 6, "gold_word": "ræistu", "is_name": False, "word": "ræisti",
            "word_ok": False, "top": "raisþi", "p_word": 0.55, "words10": [list(w) for w in words], "ctx": ctx, "gap_ix": gi}


def test_off_the_app_choice_stands():
    # no simulated gaps (or weights at β₀ = (1, 0, 0)): the reranked probabilities are the app's, renormalized
    assert np.allclose(F.fit([], "both", 1.0), F.BETA0)
    c = F.Counts(TRAIN)
    X = c.features(W10, CTX, 3)
    q = F.rerank_probs(X, F.BETA0)
    assert np.allclose(q, np.array([0.55, 0.40, 0.05]) / 1.0)
    row = F.apply(_row(), q, same_word)
    assert not row["formel_changed"] and row["word_formel"] == "ræisti" and row["word_ok_formel"] is False
    assert row["top_formel"] == "raisþi" and math.isclose(row["p_word_formel"], 0.55)
    assert row["reachable"] is True
    # a gap without candidates keeps the app's fields
    row = F.apply(_row(words=[]), np.array([]), same_word)
    assert row["word_formel"] == "ræisti" and not row["reachable"] and row["p_word_formel"] == 0.55


def test_two_raisers_make_the_plural_win():
    c = F.Counts(TRAIN)
    assert key("ræistu") in F.NUMBER and F.NUMBER[key("ræistu")] == 1 and F.NUMBER[key("ræisti")] == 0
    assert F.evidence([(key("þorir"), True), (key("ok"), False), (key("asa"), True)]) == "2+ok"
    assert F.evidence([(key("þorir"), True)]) == "1"
    assert c.agree(key("ræistu"), "2+ok") > 0 > c.agree(key("ræisti"), "2+ok")
    assert c.agree(key("stæin"), "2+ok") == 0.0
    # names in the app's reading are known from the training texts
    assert c.is_name("asa") and c.is_name("§þorfastr") and not c.is_name("stæin")
    # weights learned from simulated gaps in the training stones: the agreement gets a positive weight
    sims = []
    for i, (ctx, gold) in enumerate([(CTX, 1), ([["þorir", 0.99]] + CTX[3:], 0)] * 5):
        gi = 3 if gold == 1 else 1
        words = [["ræisti", 0.55, gold == 0, "raisþi"], ["ræistu", 0.40, gold == 1, "raisþu"], ["ræisa", 0.05, False, "raisa"]]
        sims.append((c.features(words, ctx, gi), gold))
    beta = F.fit(sims, "agree", 1.0)
    assert beta[2] > 0 and beta[1] == 0.0
    q = F.rerank_probs(c.features(W10, CTX, 3), beta)
    row = F.apply(_row(), q, same_word)
    assert row["formel_changed"] and row["word_formel"] == "ræistu" and row["word_ok_formel"] is True
    assert row["top_formel"] == "raisþu" and math.isclose(sum(p for _, p in row["formel_probs"]), 1.0, abs_tol=1e-5)
    # the probability keeps the mass outside the ten as uncertainty
    assert math.isclose(row["p_word_formel"], row["p_word_formel_renorm"] * 1.0)


def test_the_position_in_the_formula():
    c = F.Counts(TRAIN)
    assert set(c.formula) >= {key("stæin"), key("æftiR"), key("ok")}
    # after the stone word and its pronoun comes æftiR, not sun
    ctx = [["þorir", 0.99], ["ræisti", 0.99], ["stæin", 0.99], ["þannsi", 0.99], ["æftiR", 0.5]]
    X = c.features([["æftiR", 0.5, True, "aftiR"], ["sun", 0.5, False, "sun"]], ctx, 4)
    assert X[0][1] > X[1][1]
    assert F.anchors(["a", "x", "b"], 1, lambda j: True) == [(("a", 1), 0.5), (("b", -1), 0.5)]
    assert F.anchors(["x", "y"], 0, lambda j: False) == [(None, 1.0)]
    assert F.anchors(["a", "x", "x", "x", "x", "x", "x"], 6, lambda j: j == 0) == [(("a", F.MAX_DIST), 1.0)]


def test_no_text_from_a_test_stone():
    test = _rec("T 1", '"Zzyxa ok "Asa ræistu stæin þannsi æftiR "Qwerti, sun sinn.')
    c = F.Counts(TRAIN)
    assert "T 1" not in c.signa and key("zzyxa") not in c.uni and key("qwerti") not in c.uni
    # the reranker refuses a test stone among the training texts, or a simulated gap outside the training stones
    with pytest.raises(AssertionError):
        F.rerank_fold([_row(sig="T 1")], [], TRAIN + [test], [], "both", 1.0, same_word)
    with pytest.raises(AssertionError):
        F.rerank_fold([_row(sig="T 1")], [], TRAIN, [["T 1"]], "both", 1.0, same_word)
    # a simulated gap is scored with counts that leave its own group of stones out
    sim = _row(sig="P 0") | {"grp": 0}
    info = F.rerank_fold([_row(sig="T 1")], [sim], TRAIN, [["P 0", "P 1", "P 2", "P 3", "P 4", "P 5"]], "agree", 1.0, same_word)
    inner = F.Counts([r for r in TRAIN if not r["signum"].startswith("P")])
    assert inner.agr.get("2+ok", {}) == {} and info["n_sim"] == 1 and info["n_sim_reachable"] == 1
    # the simulated stones are drawn from the training stones only, in disjoint groups
    g = F.sim_groups([r["signum"] for r in TRAIN], 3, 4, seed=1)
    flat = [s for x in g for s in x]
    assert len(flat) == len(set(flat)) == 12 and set(flat) <= {r["signum"] for r in TRAIN}


def test_v2_name_class_and_extended_agreement():
    extra = (TRAIN +
             [_rec(f"A {i}", '"Þorir let ræisa stæin þannsi æftiR "Gunnar, faður sinn.') for i in range(6)] +
             [_rec(f"B {i}", '"Þorir ok "Asa þæiR ræistu stæin æftiR "Gunnar ok "Kætil, syni sina.') for i in range(6)] +
             [_rec(f"C {i}", '"Þorir ræisti stæin æftiR "Astrid, dottur sina.') for i in range(6)])
    c = F.Counts(extra)
    # proper names are excluded from formula_v2 anchors
    assert key("þorir") not in c.formula_v2 and key("gunnar") not in c.formula_v2
    # two candidate names get identical pos_v2 and skip scores (no rare-name penalty)
    ctx_nm = [["þorir", 0.99], ["ræisti", 0.99], ["stæin", 0.99], ["æftiR", 0.99], ["gunnar", 0.5], ["faður", 0.99]]
    X_nm = c.features_v2([["gunnar", 0.5, True, "kunar"], ["§sigræif", 0.5, False, "sikraif"]], ctx_nm, 4, area="Svealand")
    assert math.isclose(X_nm[0][1], X_nm[1][1]) and math.isclose(X_nm[0][5], X_nm[1][5]) and X_nm[0][6] == 0.0 and X_nm[1][6] == 0.0
    # pronoun cue þæiR gives plural agreement
    assert F.evidence2([(key("þorir"), True), (key("þæiR"), False)]) == "pl_cue"
    assert c.agree2(key("ræistu"), "pl_cue") > 0 > c.agree2(key("ræisti"), "pl_cue")
    # mood agreement: after let, infinitive beats finite; before ræisa, aux beats finite
    assert c.agree_mood(key("ræisa"), (True, False)) > c.agree_mood(key("ræisti"), (True, False))
    assert c.agree_mood(key("let"), (False, True)) > c.agree_mood(key("ræisti"), (False, True))
    # kinship agreement: after 2+ok + before sina, plural syni beats masc sg faður
    assert c.agree_np(key("syni"), ("sina", True)) > c.agree_np(key("faður"), ("sina", True))
    assert c.agree_np(key("faður"), ("sin", False)) > c.agree_np(key("dottur"), ("sin", False))
    # v2 fit returns 7-length beta with β₀ = (1, 0, ...) when empty
    assert np.allclose(F.fit([], "v2_full", 1.0), F.BETA0_V2)
