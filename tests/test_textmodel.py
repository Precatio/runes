"""Sannolikhetsmodellen i appen (src/textmodel.py): hur inskriften delas upp, vilken modell som läser den och vad som
svaras utan att någon modell behöver byggas."""
from src import textmodel


def test_lost_runes_become_gaps_and_lost_text_breaks_the_reading():
    groups, breaks = textmodel.text_groups("§A þorka- : -u- : ---...n-...- : ybir : risti")
    assert groups == ["þorka?", "?u?", "???", "n?", "?", "ybir", "risti"]
    # '...' (text lost to an unknown extent) breaks the reading after the group before it; the end of a section too
    assert 2 in breaks and 3 in breaks and breaks[-1] == len(groups) - 1


def test_a_stone_is_always_read_by_a_model_that_has_not_seen_it():
    parts = {textmodel.fold_of(s) for s in ("U 1072", "Sö 113", "Ög 136", "DR 42", "Vg 119", "U 344")}
    assert parts <= set(range(textmodel.K)) and len(parts) > 1
    assert textmodel.fold_of("U 1072") == textmodel.fold_of("U 1072")


def test_medieval_inscriptions_are_not_read(monkeypatch):
    monkeypatch.setattr(textmodel, "_data", {})
    monkeypatch.setattr(textmodel, "bundle", lambda k: (_ for _ in ()).throw(AssertionError("no model for this")))
    rec = {"signum": "X 1", "period": "M", "transliteration": "þorkil : risti", "normalization": "Þorkell risti"}
    monkeypatch.setattr(textmodel.rl, "load_rundata", lambda: [rec])
    monkeypatch.setattr(textmodel.rl, "edda_tokens", lambda: [])
    monkeypatch.setattr(textmodel.rg, "load_danish", lambda recs: {})
    out = textmodel.analyze("X 1")
    assert out["available"] is False and "vikingatida" in out["reason"]


def test_the_editors_word_boundaries_and_alternative_reading():
    t = "§P ra... ... ok rahnui (s)--(i)i ok at| |t¶otur s §Q ra... ... ok rahnui (s)--(i) iok at| |t¶otur s"
    # the model gets the runes without the editors' spaces; with words=True the spaces divide the groups too
    groups, _ = textmodel.text_groups(t)
    words, _ = textmodel.text_groups(t, words=True)
    assert groups == ["ra", "okrahnuis??iiokattoturs"]
    assert words == ["ra", "ok", "rahnui", "s??ii", "ok", "at", "totur", "s"]
    # the alternative reading (Q) divides the same runes differently: s--i iok
    alt, _ = textmodel.text_groups(textmodel.alternative_reading(t), words=True)
    assert "".join(alt) == "".join(groups) and alt[3:5] == ["s??i", "iok"]
    assert textmodel.alternative_reading("þorkil : risti") is None


def test_the_words_around_a_gap_are_compared_as_intervals():
    assert textmodel._offsets(["ok", "rahnui", "s??i"]) == [0, 2, 8]
    editors = [(0, 2), (2, 8), (8, 12), (12, 15)]
    # the model's word uis??i (6–12) against the editors' s??i (8–12) around the lost runes 9–11
    assert textmodel._covering(editors, 9, 11) == {(8, 12)} != {(6, 12)}


def test_a_gap_word_is_calibrated_by_its_class():
    k = lambda w: textmodel.rl.key(textmodel.rl.normtok(w))  # noqa: E731
    top, names = {k(w) for w in ("ok", "stæin", "guð")}, {k(w) for w in ("ragnvi", "viseti", "guð")}
    assert textmodel.gap_class("ok", top, names) == 0
    assert textmodel.gap_class("guð", top, names) == 0      # a formula word, though also a name
    assert textmodel.gap_class("§viseti", top, names) == 2 and textmodel.gap_class("viseti", top, names) == 2
    assert textmodel.gap_class("satti", top, names) == 1
    # the fitted coefficients: formula words keep their probability, a sure name is brought down
    G = ([0.5967, -0.7549, -0.4022, 0.6234, 0.4641, 0.5132, -0.108], top, names)
    assert textmodel.calibrate_gap(0.9747, "§viseti", 2, G) < 0.85
    assert textmodel.calibrate_gap(0.999, "ok", 1, G) > 0.98
    assert textmodel.calibrate_gap(0.5, "<unk>", 2, G) == 0.5 and textmodel.calibrate_gap(0.9, "ok", 1, None) == 0.9


def test_names_with_restored_runes_are_names():
    recs = [{"normalization": '"Alfdi[s] let ræisa stæin æftiR "Kar[l](?), sun sinn.'}]
    k = lambda w: textmodel.rl.key(textmodel.rl.normtok(w))  # noqa: E731
    names = textmodel.name_keys(recs)
    assert k("alfdis") in names and k("karl") in names and k("stæin") not in names


def test_the_words_of_a_gap_are_calibrated_together_and_names_keep_their_order():
    from src.textmodel import calibrate_words
    # theta: class constants (formula, other, name, composed), slopes, none (c, lost, whole, log(1 − max p), masked,
    # documented), first-choice constants; the first choice is penalized, more for names than for formula words
    theta = [0.8, 0.0, 0.1, -0.4, 0.9, 1.1, 0.8, 0.6, -0.5, 0.2, 0.0, 0.6, 0.0, 0.7, -0.5, -0.7, -0.2, -1.3]
    from src.runlm import key
    GL = (theta, 4, 6, {key("stæinn")}, {key("guðlaug"), key("gislaug")})
    cd = calibrate_words({"guðlaug": 0.41, "gislaug": 0.29, "karl": 0.09}, 3, GL)
    assert sum(cd.values()) < 1 and cd["guðlaug"] > cd["gislaug"] > 0
    assert calibrate_words({}, 2, GL) == {} and calibrate_words({"x": 0.5}, 2, None) == {"x": 0.5}


def test_compare_rundata_aligns_and_is_strict_on_short_words():
    """The blind reading against Rundata's normalization (display only): aligned word by word, short words only when equal."""
    from src import textmodel as tm
    reading = [{"word": w, "unknown": w == "?", "filled": f} for w, f in
               (("ulfR", False), ("hafiR", False), ("þoru", True), ("giald", False), ("was", False), ("?", False))]
    c = tm.compare_rundata(reading, '§A "UlfR hafiR þry giald ... vas "Tosti')
    got = [(p["model"], p["rundata"], p["same"]) for p in c["pairs"]]
    assert ("ulfR", "ulfR", True) in got and ("giald", "giald", True) in got
    assert ("þoru", "þry", False) in got        # same_word's ratio would let these pass; short words must be equal
    assert ("was", "vas", True) in got          # w and v are one letter
    assert c["filled"] == 1 and c["filled_same"] == 0


def test_textmodel26_formel_calibration_and_rerank():
    import json, os
    from src import runlm_formel as rf, textmodel as tm
    assert tm.VERSION == "textmodel-26"
    assert tm.MODEL.get("clean_lemma") is True and tm.FILL.get("fix_cands") is True
    cal_path = os.path.join(tm.rl.ROOT, "data", "runlm_calibration.json")
    cal = json.load(open(cal_path, encoding="utf-8"))
    fm = cal.get("formel") or {}
    assert fm.get("features") == "v2_area" and fm.get("l2") == 3.0
    assert set(fm.get("beta_by_fold", {})) == {"0", "1", "2", "3", "4"}
    assert len(fm.get("beta_mean", [])) == len(rf.BETA0_V2)
    # Verify _rerank_gap_words preserves the top-10 probability mass and prefers agreeing verb
    recs = [{"signum": f"U {i}", "period": "V", "transliteration": "a : ok : b : letu : raisa : stain",
             "normalization": '"A ok "B letu ræisa stæin.'} for i in range(6)]
    counts = rf.Counts(recs)
    wdist = {"let": 0.45, "letu": 0.40, "satti": 0.05}
    ctx = [("§a", 0.99), ("ok", 0.99), ("§b", 0.99), ("let", 0.45), ("ræisa", 0.99), ("stæin", 0.99)]
    rr = tm._rerank_gap_words(counts, fm["beta_mean"], "v2_area", wdist, ctx, 3, "U 999")
    assert abs(sum(rr.values()) - sum(wdist.values())) < 1e-6
    assert max(rr, key=rr.get) == "letu"
