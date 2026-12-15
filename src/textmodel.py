"""Sannolikhetsmodellen i appen (inskriftssidans panel "Läsning och luckor"): för en vikingatida inskrift modellens
läsning ord för ord, ifyllning av förlorade runor – med det som syns av dem, om användaren anger det –, datering ur
språket och översättningsutkast på svenska och engelska. Bygger på src/runlm.py och src/rungloss.py; proven och
siffrorna finns i METHODS.md, avsnitt 8.1.

En inskrift läses alltid av en modell som inte är tränad på den. Inskrifterna delas i fem delar efter signum, och en
inskrift i del k läses av modellen som tränats på de fyra andra – annars skulle en lucka som Rundata har återställt
fyllas av en modell som redan läst återställningen. Modellerna byggs först när de behövs (omkring en halv minut
vardera) och resultaten sparas per inskrift i data/cache/textmodel/."""
import json
import math
import os
import re
import tempfile
import threading
import zlib
from collections import Counter, OrderedDict
from datetime import datetime, timezone

from src import runlm as rl
from src import runlm_formel as rf
from src import rungloss as rg

VERSION = "textmodel-26"
K = 5
CACHE = os.path.join(rl.ROOT, "data", "cache", "textmodel", VERSION)
CACHE_LOO = CACHE + "-loo"  # readings with the leave-one-out model
MAX_GAP = 4  # longer runs of lost runes are left open: the masking test covers 1–4 runes
# Soft traces (trace_eps): a misread trace costs a factor 0.05 per rune instead of ruling out the right answer. With one
# trace in five misread, whole words were 73 % right against 44 % with hard traces (scripts/runlm_restore_test.py).
# each stone read with its carver's own divider rate (rl.stone_divider_rate) instead of the corpus rate: word boundaries
# +0.31 percentage points on the runestones of the reading test (95 %: +0.12 to +0.49), the words unchanged (textmodel-15)
OWN_D = True
# name_cands=40 (textmodel-18): namnmatcharens kandidater med egen kvot, så att sällsynta namn når poängsättningen i
# stället för att drunkna bland ordförrådets kandidater. A/B på samma maskeringsprov: 8 luckor vunna (guðfastr,
# þormóð, huskarl …), ingen förlorad; dokumenterade luckor 248 → 249 rätt av 361, ≥95-felantalet oförändrat.
# fix_cands=True (textmodel-26): rättar kandidatgenereringen vid sammansatta namn (§-grannar),
# odelade grupper och breddar kandidatlistan (högst 3 stavningar per lemma i första passet).
FILL = dict(window=None, char_fills=15, context_cands=True, n_cands=100, by_word=True, near_km=10.0, lam_near=0.1,
            trace_eps=0.05, name_cands=40, fix_cands=True)
# clean_lemma=True (textmodel-26): nycklar lemma_of på key(w) med stavningsöverlapp ≥ 0,60 och maxdiameter lev ≤ 2
# (rättar transitiv hopslagning av 15 orelaterade ord i en komponent). Plan låst innan resultat
# (analysplaner/2026-12-08-runlm-och-formel-tm26.md, sha a1b26e55); v2_area + L2=3 valt på veck 0, veck 1–4 mot tm19:
# +28/−17 (+11 netto, same_word +10), mot tm25: +31/−23 (+8 netto, verb +10/−4, namn +7/−4); dok5 med ny kalibrering:
# 255/361 rätt (163 ≥95 % med 2 fel = 98,8 %).
MODEL = dict(aligned=True, lam_name=0.05, contexts=True, alpha=100.0, kappa_e=50.0, lm_beta=200.0, lam_class=0.2,
             tolerance=0.02, tol_max_rules=2, clean_lemma=True)
EPOCH_LABEL = {"800": "800-talet", "900": "900-talet", "1000": "1000–1070", "1100": "1070–1150"}
# What the tests showed (METHODS.md 8.1), shown with the results so that a reader can judge them. Runestones, with the
# calibrated choice of textmodel-26 (scripts/runlm_list_calibrate.py + v2_area formel reranker, cross-validated with
# whole stones held out; utdata/runlm_forfining/tm26/kalib/fit_rapport.txt and dok5_kal26): masking inside a word (698;
# 0.774), whole words (698; 0.602), sure_right at ≥ 95 % over both masking sets (422/428 = 0.986), editors' restored
# gaps at ≥ 95 % (279/281 = 0.993), documented gaps end to end (361; 255 right = 0.706, 161/163 = 0.988 at ≥ 95 %).
VALIDATION = {"inside_word": 0.774, "whole_word": 0.602, "sure_right": 0.986, "rundata_sure": 0.993,
              "with_traces": 0.842, "with_misread_traces": 0.769, "dating_epoch": 0.585, "dating_near": 0.948,
              "documented_right": 0.706, "documented_sure": 0.988}

_lock = threading.Lock()  # guards the dictionaries below; held only to look up or store, never while a model is built
_build_lock = threading.Lock()  # one model built at a time (about 30 s and 400 MB each)
_data_lock = threading.Lock()
_compute = threading.Lock()  # one reading at a time: the models' caches are shared
# The fold models kept in memory, least recently used first: about 400 MB each, so only the latest TEXTMODEL_BUNDLES
# (a model that has to be built again gives the same readings, only 30 s later). All K by default, so a script that
# walks the stones in signum order (folds in effectively random order) builds each model once; the API sets 2
# (api/main.py), since a reader opens a few stones at a time.
MAX_BUNDLES = max(1, int(os.environ.get("TEXTMODEL_BUNDLES", str(K))))
_bundles: "OrderedDict[int, dict]" = OrderedDict()
_loo: dict = {}
_data: dict = {}


def fold_of(signum: str) -> int:
    return zlib.crc32(signum.encode("utf-8")) % K


def _records() -> dict:
    if "sites" in _data:  # the last entry _load_records sets: the records are complete
        return _data
    with _data_lock:
        return _load_records()


def _load_records() -> dict:
    if "by" not in _data:
        recs = rl.load_rundata()
        cal = os.environ.get("RUNLM_CALIBRATION") or os.path.join(rl.ROOT, "data", "runlm_calibration.json")
        cal_data = json.load(open(cal, encoding="utf-8")) if os.path.exists(cal) else {}
        _data.update(recs=recs, by={r["signum"]: r for r in recs},
                     V=[r for r in recs if rl.viking(r) and r.get("transliteration") and r.get("normalization")],
                     da=rg.load_danish(recs), edda=rl.edda_tokens(),
                     T=cal_data.get("dating_temperature"),
                     B=(cal_data.get("word_recal") or {}).get("B"),
                     G=cal_data.get("gap_recal"),
                     GL=cal_data.get("gap_list"),
                     FM=cal_data.get("formel"))
        if _data["G"]:
            _data["G"] = (_data["G"]["B"], set(_data["G"]["top50"]), name_keys(recs))
        if _data["GL"]:
            _data["GL"] = (_data["GL"]["theta"], _data["GL"]["classes"], _data["GL"]["kmax"], set(_data["GL"]["top50"]),
                           name_keys(recs))
        # names on nearby stones come from the whole corpus (the stone itself left out), not only from the stones the
        # stone's model learned from: a companion stone in the same held-out part is no leak about this one
        _data["sites"] = rl.name_sites(_data["V"])
    return _data


def bundle(k: int) -> dict:
    """The model, glossaries and Old Norse forms learned from every inscription outside part k."""
    def cached():
        with _lock:
            b = _bundles.get(k)
            if b is not None:
                _bundles.move_to_end(k)
            return b
    b = cached()
    if b is not None:  # a reading whose model is built does not wait for another fold's being built
        return b
    with _build_lock:
        b = cached()  # built by the request this one waited for
        if b is None:
            b = _build(lambda r: fold_of(r["signum"]) != k)
            if isinstance(b, dict) and "formel_beta" in b:
                by_fold = ((_data.get("FM") or {}).get("beta_by_fold") or {})
                if str(k) in by_fold:
                    b["formel_beta"] = by_fold[str(k)]
            with _lock:
                _bundles[k] = b
                while len(_bundles) > MAX_BUNDLES:
                    _bundles.popitem(last=False)
        return b


def bundle_loo(signum: str) -> dict:
    """The same, learned from every inscription but this one (leave one out): for reading a single stone, the model also
    sees the stones in its own part, such as a sister stone (Sö 208 for Sö 206). About 20 s to build; the latest is kept."""
    with _lock:
        b = _loo.get(signum)
    if b is not None:
        return b
    with _build_lock:
        with _lock:
            b = _loo.get(signum)
        if b is None:
            with _lock:
                _loo.clear()  # the old one goes before the new one is built, as before
            b = _build(lambda r: r["signum"] != signum)
            with _lock:
                _loo[signum] = b
        return b


def _lexicon_kwargs(keep) -> dict:
    """The literature lexicon (textmodel-22 candidate, analysplaner/2026-10-30-litteraturlexikon.md) for the tests
    that read through this layer (documented gaps, Malt, Rök): RUNLM_LIT and RUNLM_LEX are the weights of the
    literature list and the dictionary list, RUNLM_NAMES_LIT=1 adds Peterson's names (none whose entry cites a
    held-out stone). Unset = off, which is the app's setting."""
    lit, lex, names = float(os.environ.get("RUNLM_LIT") or 0), float(os.environ.get("RUNLM_LEX") or 0), os.environ.get("RUNLM_NAMES_LIT")
    if not (lit or lex or names):
        return {}
    ld = os.path.join(rl.ROOT, "data", "cache", "literature", "lexikon")
    out = {}
    if lit:
        out.update(lit_tokens=json.load(open(os.path.join(ld, "litteratur.json"))), lam_lit=lit)
    if lex:
        out.update(lex_words=json.load(open(os.path.join(ld, "lexikon.json"))), lam_lex=lex)
    if names:
        held = {re.sub(r"\s+", "", r["signum"]) for r in _records()["V"] if not keep(r)}
        out["extra_names"] = [n["name"] for n in json.load(open(os.path.join(ld, "namn.json")))
                              if not any(re.sub(r"\s+", "", x) in held for x in n["signa"])]
    return out


def _build(keep) -> dict:
    if True:
        d = _records()
        train_v = [r for r in d["V"] if keep(r)]
        m = rl.Model(train_v, edda_tokens=d["edda"], **MODEL, **_lexicon_kwargs(keep))
        rest = [r for r in d["recs"] if keep(r)]
        da_recs = [dict(r, translation_da=d["da"][r["signum"]]) for r in rest if r["signum"] in d["da"]]
        # how common each word is in the texts the model learned from, over all its normalized forms (for recal)
        freq = Counter(rl.normtok(b_) for r in train_v for _, p in rl.sections(r["normalization"])
                       for b_ in rl.norm_words(p))
        fk = Counter()
        for w_, c_ in freq.items():
            fk[rl.key(w_)] += c_
        fm = d.get("FM") or {}
        beta = fm.get("beta_mean") if fm else None
        return {
            "model": m, "fk": fk, "en": rg.Glossary([r for r in rest if r.get("translation_en")]),
            "da": rg.Glossary(da_recs, field="translation_da", words=rg._danish, src="normalization_ows") if da_recs else None,
            "ows": rg.ows_map(rest),
            "formel_counts": rf.Counts(train_v) if beta is not None else None,
            "formel_beta": beta,
            "formel_features": fm.get("features", "v2_area")}


def recal(b: dict, p: float, w: str, runes: str, B) -> float:
    """The calibrated probability that a word in the reading is right (data/runlm_calibration.json, word_recal): the
    model's own probability is too sure – said 70 %, right 40 % – and less so for common words with a usual spelling."""
    if not B or w == "<unk>":
        return p
    fk, m = b["fk"], b["model"]
    p = min(max(p, 1e-4), 1 - 1e-4)
    lch = max(math.log(max(m.index.get(runes, {}).get(w, 0.0), 1e-12)), -12.0)
    x = [1.0, math.log(p / (1 - p)), math.log1p(fk[rl.key(w)]), float(fk[rl.key(w)] == 0), math.log(len(runes)), lch]
    return 1 / (1 + math.exp(-sum(a * c for a, c in zip(x, B, strict=False))))


def name_keys(recs) -> set[str]:
    """The keys of every word Rundata writes as a name ("Ragnvi) somewhere in its normalizations."""
    return {rl.key(rl.normtok(re.sub(r"[\[\](){}<>?]", "", w.lstrip('"')))) for r in recs if r.get("normalization")
            for w in re.findall(r'"[^\s,.;:!]+', r["normalization"])}  # "Alfdi[s]: restored runes count too


def gap_class(word: str, top: set[str], names: set[str], composed: bool = False) -> int:
    """0 a formula word (the 50 most common), 1 another word, 2 a name (marked § by the model, or written as a name in
    Rundata). A formula word that is also a name ("Guð") counts as a formula word. composed: a name the model has put
    together of name elements (§) is a class of its own, 3."""
    k = rl.key(rl.normtok(word.lstrip("§")))
    if k in top:
        return 0
    if composed and word.startswith("§"):
        return 3
    return 2 if (word.startswith("§") or k in names) else 1


def calibrate_gap(p: float, word: str, n_lost: int, G, whole: bool = False) -> float:
    """The calibrated probability for a word in a gap (data/runlm_calibration.json, gap_recal): P(right) =
    sigmoid(a_class + b_class·logit(p) + c·log(lost runes) [+ d·whole word lost]), the class from gap_class. Fitted on
    gaps the editors have filled and, since textmodel-15, on documented gaps (runes known from older drawings, lost for
    physical reasons like the gaps in the app) and masked words, at the level of the documented gaps
    (scripts/runlm_gap_calibrate.py). whole: the gap covers a whole word (no preserved rune of it)."""
    if not G or word == "<unk>" or p <= 0:
        return p
    B, top, names = G
    # 2K + 1 coefficients (K classes: three, or four with the composed names on their own), + 1 with the whole-word term
    K, has_whole = (len(B) - 1) // 2, (len(B) - 1) % 2 == 1
    cls = gap_class(word, top, names, composed=K > 3)
    q = min(max(p, 1e-4), 1 - 1e-4)
    oh = [1.0 if cls == k else 0.0 for k in range(K)]
    x = oh + [o * math.log(q / (1 - q)) for o in oh] + [math.log(max(1, n_lost))] + ([1.0 if whole else 0.0] if has_whole else [])
    return 1 / (1 + math.exp(-sum(c * v for c, v in zip(B, x, strict=False))))


def calibrate_words(dist: dict, n_lost: int, GL, whole: bool = False) -> dict:
    """All the words of a gap calibrated together (data/runlm_calibration.json, gap_list; scripts/runlm_list_calibrate.py):
    each of the gap's kmax most probable words gets u = a_class + b_class · log p (+ r_class for the first choice, whose
    probability is too high because it was chosen for being the highest), "none of them" gets
    u0 = c + d · log(lost runes) + e · whole word + f · log(1 − largest p) + the documented gaps' constant, and the
    probabilities are a softmax over the words and "none". What "none" gets is left unassigned; words beyond the kmax
    get 0."""
    if not GL or not dist:
        return dist
    theta, K, kmax, top, names = GL
    items = [(w, p) for w, p in sorted(dist.items(), key=lambda kv: -kv[1]) if w != "<unk>" and p > 0][:kmax]
    if not items:
        return dist
    a, b, c, r = theta[:K], theta[K:2 * K], theta[2 * K:2 * K + 6], theta[2 * K + 6:]
    cl = [gap_class(w, top, names, composed=True) for w, _ in items]
    us = [a[k] + b[k] * math.log(p) + (r[k] if i == 0 else 0.0) for i, ((w, p), k) in enumerate(zip(items, cl, strict=False))]
    z = [1.0, math.log(max(1, n_lost)), 1.0 if whole else 0.0, math.log(max(1 - items[0][1], 1e-6)), 0.0, 1.0]
    u0 = sum(ci * zi for ci, zi in zip(c, z, strict=False))
    mx = max(us + [u0])
    ex = [math.exp(u - mx) for u in us]
    tot = sum(ex) + math.exp(u0 - mx)
    out = {w: 0.0 for w in dist}
    out.update({w: e / tot for (w, _), e in zip(items, ex, strict=False)})
    return out


def text_groups(translit: str, words: bool = False) -> tuple[list[str], list[int]]:
    """The carved groups with every lost rune ('-') written '?', and the groups followed by a break: text lost to an
    unknown extent ('...') or a sign that is not read, where the reading starts afresh. words=True: the editors' word
    boundaries too (the spaces of the transliteration), which the model otherwise chooses for itself."""
    groups, breaks = [], []
    for _, t in rl.sections(translit):
        for g in re.split(rl.DIV, rl.clean_translit(t)):
            for c in (g.split() if words else [re.sub(r"\s+", "", g)]):
                c = rl.runekey(c).replace("-", "?")
                pieces = re.split(r"([^a-zþðæøåöäąR?]+)", c)
                for q, p in enumerate(pieces):
                    if q % 2 == 1:  # a separator: a break after the group before it
                        if groups and p.strip():
                            breaks.append(len(groups) - 1)
                    elif p:
                        groups.append(p)
        if groups:
            breaks.append(len(groups) - 1)  # a new section starts afresh
    return groups, sorted(set(breaks))


def alternative_reading(translit: str) -> str | None:
    """The transliteration with Rundata's alternative readings (sections labelled Q) in place of the main ones, or None
    when there are none. On U Fv1971;212B the main reading divides s--ii ok, the alternative s--i iok."""
    secs, lab = [], ""
    for p in re.split(r"(§[A-Z]+)", translit or ""):
        if re.fullmatch(r"§[A-Z]+", p):
            lab = p[1:]
        elif p.strip():
            secs.append((lab, p))
    alt = {lab[:-1]: p for lab, p in secs if lab.endswith("Q")}
    if not alt:
        return None
    main = [(lab[:-1] if lab.endswith("P") else lab, p) for lab, p in secs if not lab.endswith("Q")]
    return " ".join(f"§{base or 'A'}X {alt.get(base, p)}" for base, p in main)


def _parts(groups, breaks):
    """The text without its open gaps: pieces of the groups and where the reading may break at no cost."""
    parts, sg = [], []
    for idx, grp in enumerate(groups):
        pieces = [p for p in grp.split("?") if p]
        for q, p in enumerate(pieces):
            parts.append(p)
            if q < len(pieces) - 1 or idx in breaks or (q == len(pieces) - 1 and grp.endswith("?")):
                sg.append(len(parts) - 1)
    return parts, sg


def _safe(signum: str) -> str:
    return re.sub(r"[^A-Za-z0-9ÅÄÖåäöÆØæø;_-]+", "_", signum)


def analyze(signum: str, allowed: dict | None = None, loo: bool = False) -> dict:
    """The model's reading of an inscription. allowed: {gap number: for each lost rune of the gap the runes its
    visible remains allow ('' or None: nothing visible)}; without it the result is cached. loo: read with the model
    learned from every other inscription (bundle_loo) instead of the one that has not seen the stone's whole part; the
    tests (VALIDATION) are made with the parts, so for a single stone the figures are if anything cautious."""
    d = _records()
    r = d["by"].get(signum)
    if r is None:
        raise KeyError(signum)
    base = {"signum": signum, "version": VERSION, "validation": VALIDATION, "model": "loo" if loo else "fold"}
    if not (rl.viking(r) and r.get("transliteration")):
        return {**base, "available": False,
                "reason": "Modellen är byggd för vikingatida inskrifter med en translitterering i Rundata."}
    path = os.path.join(CACHE_LOO if loo else CACHE, _safe(signum) + ".json")
    if not allowed and os.path.exists(path):
        try:
            # the test figures describe the model, not the stone: always today's (a batch may have saved older ones)
            out = json.load(open(path, encoding="utf-8"))
            if out.get("translation") is not None and out["translation"].get("draft") != DRAFT and out.get("reading"):
                # a reading saved with an older draft glossary: the drafts again from the saved words (no new reading)
                b = bundle_loo(signum) if loo else bundle(fold_of(signum))
                vocab = ["<unk>" if x.get("unknown") else ("§" + x["word"] if x.get("name") else x["word"]) for x in out["reading"]]
                out["translation"] = _drafts(vocab, b)
                _save(path, out)
            return _with_forms({**out, "validation": VALIDATION})
        except ValueError:
            pass
    groups, breaks = text_groups(r["transliteration"])
    if sum(len(g.replace("?", "")) for g in groups) < 4:
        return {**base, "available": False, "reason": "För få läsbara runor för att läsa texten."}
    b = bundle_loo(signum) if loo else bundle(fold_of(signum))
    with _compute:
        out = _read(r, groups, breaks, b, allowed, base, d)
    if not allowed:
        _save(path, out)
    return _with_forms(out)


DRAFT = 4  # the draft's version: 2 = SV_MORE in rungloss; 3 = a gloss per word; 4 = the glosses strict (2026-11-20)


def _drafts(vocab: list, b: dict) -> dict:
    """The word-by-word drafts: the whole text (kept for the API) and one gloss per word of the reading, shown only for
    the words where the model reads otherwise than Rundata or has filled runes (a word-by-word draft is no Swedish)."""
    # strict: a word whose gloss has no checked Swedish word keeps its Old Norse form, and a name stays as read
    gloss = [{"sv": "" if w == "<unk>" else rg.swedish([w], b["en"], b["da"], b["ows"], reorder=False, strict=True),
              "en": "" if w == "<unk>" else b["en"].translate([w])} for w in vocab]
    return {"sv": rg.swedish(vocab, b["en"], b["da"], b["ows"]), "en": b["en"].translate(vocab), "gloss": gloss,
            "draft": DRAFT}


def _save(path: str, out: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # a temporary file of its own: two readings of the same stone at once must not share one
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=os.path.dirname(path), suffix=".tmp",
                                     delete=False) as fh:
        json.dump(out, fh, ensure_ascii=False)
    os.replace(fh.name, path)


def _with_forms(out: dict) -> dict:
    """The reading's runic Swedish and Old West Norse forms beside the drafts, and the comparison with Rundata's reading
    (computed on showing, also for cached readings saved before 2026-11-20)."""
    if out.get("translation") is not None and out.get("reading"):
        out = {**out, "translation": {**out["translation"], "words": word_forms(out["reading"])}}
        r = _records()["by"].get(out.get("signum"))
        if r is not None:
            out["compare"] = compare_rundata(out["reading"], r.get("normalization") or "")
            # the editors' translations: Runor 2020's Swedish where it has one, Rundata's English (shown as the
            # translation; the model's glosses only where its reading differs)
            from src import runor
            ro = runor.for_inscription(r) or {}
            out["editors"] = {"sv": ro.get("translation_sv"), "en": r.get("translation_en") or None,
                              "sv_source": "Runor 2020 (Riksantikvarieämbetet), Samnordisk runtextdatabas" if ro.get("translation_sv") else None,
                              "en_source": "Rundata (Samnordisk runtextdatabas, Uppsala universitet)"}
    return out


def compare_rundata(reading: list[dict], normalization: str) -> dict:
    """The blind reading set against Rundata's normalization of the same stone, word by word, AFTER the reading (the
    model never sees it while reading). Aligned on the words in plain letters (difflib); a pair counts as the same word
    when equal in plain letters, or for words of five letters or more by rl.same_word (another case form or
    normalization of it). Display only; nothing is scored on it."""
    import difflib
    theirs = [rl.normtok(w.lstrip('"')) for _, sec in rl.sections(normalization) for w in rl.norm_words(sec)]
    theirs = [w for w in theirs if w and w not in ("...", "…")]
    mine = [x for x in reading]
    a = [rl._fold("" if x.get("unknown") else x["word"]) for x in mine]
    b = [rl._fold(w) for w in theirs]
    pairs = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        n = max(i2 - i1, j2 - j1)
        for k in range(n):
            x = mine[i1 + k] if i1 + k < i2 else None
            y = theirs[j1 + k] if j1 + k < j2 else None
            m = None if x is None else ("…" if x.get("unknown") else x["word"])
            fa = (rl._fold(x["word"]) if x is not None and not x.get("unknown") else "").replace("w", "v")
            fb = rl._fold(y or "").replace("w", "v")
            # short words only when equal: same_word's likeness ratio lets þoru pass for þry
            same = bool(fa and fb and (fa == fb or (min(len(fa), len(fb)) >= 5 and rl.same_word(x["word"], y))))
            pairs.append({"model": m, "rundata": y, "same": same, "filled": bool(x and x.get("filled")),
                          "i": (i1 + k) if x is not None else None})
    both = [p for p in pairs if p["model"] and p["rundata"]]
    return {"pairs": pairs, "n_same": sum(p["same"] for p in pairs), "n_pairs": len(both),
            "filled_same": sum(1 for p in pairs if p["filled"] and p["same"]),
            "filled": sum(1 for p in pairs if p["filled"])}


def _offsets(groups):
    """Where each group starts in the text with every rune and lost rune counted."""
    out, at = [], 0
    for g in groups:
        out.append(at)
        at += len(g)
    return out


def _covering(intervals, a, e):
    """The (start, end) intervals that overlap [a, e)."""
    return {(s, t) for s, t in intervals if s < e and a < t}


def _rerank_gap_words(counts, beta, feats: str, wdist: dict, sent_words: list[str],
                      gap_word_idx: int, signum: str | None) -> dict:
    """Rerank a gap's top-10 candidate words with the formel/agreement model (textmodel-26),
    preserving the top-10 probability sum so downstream list calibration sees the exact same scale."""
    if not wdist or counts is None or beta is None or not (0 <= gap_word_idx < len(sent_words)):
        return wdist
    w10 = [(w, p) for w, p in sorted(wdist.items(), key=lambda kv: -kv[1]) if w != "<unk>" and p > 0][:10]
    if len(w10) < 2:
        return wdist
    s = sum(p for _, p in w10)
    X = rf.extract_features(counts, w10, sent_words, gap_word_idx, feats, signum=signum)
    q = rf.rerank_probs(X, beta)
    out = dict(wdist)
    for (w, _), qi in zip(w10, q, strict=False):
        out[w] = float(qi * s)
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def _read(r, groups, breaks, b, allowed, base, d, trace_at=None, alt=True):
    """trace_at: the traces by a lost rune's place in the text (every rune counted), instead of allowed – to carry them
    over to another division into words. alt: also read with the editors' word boundaries where they differ from the
    model's around a gap."""
    m = b["model"]
    site = (float(r["lat"]), float(r["lon"])) if r.get("lat") is not None and r.get("lon") is not None else None
    every = [(gi, x.start(), x.end()) for gi, g in enumerate(groups) for x in re.finditer(r"\?+", g)]
    # runs of lost runes close together in one group (?a??bi?rn) are filled as one (rl.merge_runs)
    _, runs, _, _ = rl.merge_runs(groups, every)
    lost = {sp: [i for i in range(sp[1], sp[2]) if groups[sp[0]][i] == "?"] for sp in runs}
    fillable = [sp for sp in runs if len(lost[sp]) <= MAX_GAP]
    work = list(groups)
    for gi, a, e in fillable:
        work[gi] = work[gi][:a] + "?" * (e - a) + work[gi][e:]
    off = _offsets(groups)
    if trace_at is not None:
        user = {}
        for sp in fillable:
            vals = [trace_at.get(off[sp[0]] + i) for i in lost[sp]]
            if any(vals):
                user[sp] = vals
    else:
        user = {fillable[int(n)]: v for n, v in (allowed or {}).items()
                if str(n).isdigit() and int(n) < len(fillable) and len(v) == len(lost[fillable[int(n)]])}
    trace_at = {off[sp[0]] + i: v for sp, vals in user.items() for i, v in zip(lost[sp], vals, strict=False) if v}
    traces, hard = {}, {}
    for sp in fillable:
        gi, a, e = sp
        seen = dict(zip(lost[sp], user.get(sp, [None] * len(lost[sp])), strict=False))
        cons = [seen[i] or None if i in seen else groups[gi][i] for i in range(a, e)]
        if any(c is not None for c in cons):
            traces[sp] = cons
            hard[sp] = [i - a for i in range(a, e) if i not in seen]  # the preserved runes inside the gap
    details, positions = {}, {}
    near = [(la, lo, nm, ck) for sg, la, lo, nm, ck in d["sites"] if sg != r["signum"]]
    # the carver's own share of marked word boundaries (rl.stone_divider_rate), for the filling and the reading
    dr = rl.stone_divider_rate(m, work, breaks) if OWN_D else None
    combos, gaps, words = (rl.restore_all(m, work, signs=breaks, only=fillable, site=site, allowed=traces, details=details,
                                          positions=positions, hard=hard, near_sites=near, div_rate=dr, **FILL) if fillable else ([], [], {}))
    best = list(combos[0][0]) if combos else []
    orig_top = {n: max(wd, key=wd.get) for n, wd in words.items() if wd}
    # Formel- och kongruensomrankning (textmodel-26): omrankar topp-10 orden i enkelordsluckor utifrån
    # meningens preliminära läsning (numerus, modus, NP-kongruens, positions- och landskapsmönster) före kalibrering.
    if gaps and b.get("formel_counts") is not None and b.get("formel_beta") is not None:
        filled_pre = list(groups)
        for (gi, a, e), f in sorted(zip(gaps, best, strict=False), key=lambda x: (-x[0][0], -x[0][1])):
            filled_pre[gi] = filled_pre[gi][:a] + f + filled_pre[gi][e:]
        parts_pre, sg_pre = _parts(filled_pre, breaks)
        _, read_pre, _, _, _, _ = rl.decode_epochs(m, parts_pre, sg_pre, path=rl.context(r)[:5], d=dr)
        sent_ctx = [(w, p) for _, _, w, p in read_pre]
        feats = b.get("formel_features", "v2_area")
        fc, fb = b["formel_counts"], b["formel_beta"]
        for n, ((gi, a, e), f) in enumerate(zip(gaps, best, strict=False)):
            wd = words.get(n) or {}
            if not wd or (positions.get(n) and len({max(p_, key=p_.get) for p_ in positions[n] if p_}) > 1):
                continue
            at = sum(len(x.replace("?", "")) for x in filled_pre[:gi]) + len(filled_pre[gi][:a].replace("?", ""))
            a_, e_ = at, at + len(f)
            hits = [wi for wi, (i, j, _, _) in enumerate(read_pre) if i < e_ and a_ < j]
            if len(hits) != 1:
                continue
            wi = hits[0]
            words[n] = _rerank_gap_words(fc, fb, feats, wd, sent_ctx, wi, r["signum"])
            if positions.get(n):
                positions[n] = [_rerank_gap_words(fc, fb, feats, p_, sent_ctx, wi, r["signum"]) if p_ else p_
                                for p_ in positions[n]]
    if gaps:
        # the word with the highest calibrated probability (or reranked top word without GL) is the gap's choice:
        # the filling follows the chosen word. Gaps whose filling covers two words (merge_runs) keep the model's choice.
        for n, (gi, a, e) in enumerate(gaps):
            wd = words.get(n) or {}
            if not wd or (positions.get(n) and len({max(p_, key=p_.get) for p_ in positions[n] if p_}) > 1):
                continue
            if d.get("GL"):
                whole_pre = a == 0 and e == len(work[gi])
                cd = calibrate_words(wd, len(lost[(gi, a, e)]), d["GL"], whole_pre)
                w_star = max(cd, key=cd.get)
                if cd[w_star] <= 0:
                    w_star = max(wd, key=wd.get)
            else:
                w_star = max(wd, key=wd.get)
            if w_star == orig_top.get(n):
                continue
            lm = m.lemma(w_star)
            fits = [(p_, f_) for f_, p_, w_ in details.get(n, []) if w_ and w_ != "<unk>" and m.lemma(w_) == lm]
            if fits:
                best[n] = max(fits)[1]
    filled = list(groups)
    for (gi, a, e), f in sorted(zip(gaps, best, strict=False), key=lambda x: (-x[0][0], -x[0][1])):
        filled[gi] = filled[gi][:a] + f + filled[gi][e:]
    parts, sg = _parts(filled, breaks)
    # read in the stone's branch of the spelling tree (era to landscape), as in the calibration
    _, read, _, text, _, ll = rl.decode_epochs(m, parts, sg, path=rl.context(r)[:5], d=dr)
    # each letter of the read text at its place among all runes, lost ones counted (open gaps are not in the text)
    at_rune = [off[gi] + k for gi, g in enumerate(filled) for k, c in enumerate(g) if c != "?"]
    # where the filled runes stand in the read text, and where the text breaks
    spans = []
    for (gi, a, _e), f in zip(gaps, best, strict=False):
        at = sum(len(x.replace("?", "")) for x in filled[:gi]) + len(filled[gi][:a].replace("?", ""))
        spans.append((at, at + len(f)))
    ends, pos = set(), 0
    for i, p in enumerate(parts):
        pos += len(p)
        if i in sg:
            ends.add(pos)
    n_lost = [len(lost[sp]) for sp in gaps]
    # a gap that covers a whole word of the reading (none of its runes preserved) is calibrated as such
    whole = [any(a_ <= i and j <= e_ for i, j, _, _ in read if i < e_ and a_ < j) for a_, e_ in spans]

    def cal_dist(dist, k, whole=False):
        if d.get("GL"):
            return calibrate_words(dist, k, d["GL"], whole)
        return cal_dist16(dist, k, whole)

    def cal_dist16(dist, k, whole=False):
        """The words of a gap with the model's first choice calibrated by its class (scripts/runlm_gap_calibrate.py) and
        the others at most at their own probability: scaled down when the first choice gains, never up when it loses;
        what is not given to any word is left unassigned. On the documented gaps (utdata/runlm_forfining/alt_kalib.py)
        the alternatives then got 44 right where 41 were, while sharing out what the first choice lost (textmodel-15)
        gave them 57 and made a strong alternative equal to the first choice. An alternative can thus end above the
        first choice, when the first is a word of a class the model is often wrong about (textmodel-16)."""
        if not d.get("G") or not dist:
            return dist
        w0, p0 = max(dist.items(), key=lambda kv: kv[1])
        if w0 == "<unk>" or p0 >= 1:
            return dist
        c0 = calibrate_gap(p0, w0, k, d["G"], whole)
        scale = min(1.0, (1 - c0) / (1 - p0))
        return {w: (c0 if w == w0 else p * scale) for w, p in dist.items()}

    def p_filled(i, j, w):
        """A word with filled runes is as probable as that word in its gaps (the reading itself takes the filling as
        given): the smallest probability of the word over the gap positions it covers. A gap of two runs filled as
        one can cover the end of one word and the start of the next; each word is judged where it stands."""
        def q(dist):
            return (sum(q_ for w_, q_ in dist.items() if w_ != "<unk>" and rl.same_word(w_, w)) if w != "<unk>"
                    else dist.get("<unk>", 0.0))
        qs = [q(cal_dist(positions[n][o] if positions.get(n) else words.get(n, {}), n_lost[n], whole[n]))
              for n, (a_, e_) in enumerate(spans) if i < e_ and a_ < j
              for o in range(max(i, a_) - a_, min(j, e_) - a_)]
        return min(qs) if qs else None

    reading = []
    for i, j, w, p in read:
        filled = any(i < e_ and a_ < j for a_, e_ in spans)
        pf = p_filled(i, j, w) if filled else None
        reading.append({"runes": text[i:j], "word": w.lstrip("§"), "name": w.startswith("§"), "unknown": w == "<unk>",
                        # an unknown word is no claim about a word: no probability (plan b18f81cd, 2026-11-20)
                        "p": None if w == "<unk>" else round(pf if pf is not None else recal(b, p, w, text[i:j], d["B"]), 4),
                        "filled": filled,
                        "break_after": j in ends})
    prior = {e: (m.epoch_prior[e] or 1) for e in rl.EPOCHS}
    dating = rl.epoch_posterior(ll, prior, d["T"] or 1.0)
    vocab = [w for _, _, w, _ in read]
    out = {
        **base, "available": True, "computed_at": datetime.now(timezone.utc).isoformat(), "calibrated": bool(d["B"]), "gap_calibrated": bool(d.get("G")),
        "groups": groups, "reading": reading,
        "gaps": [{"number": n, "group": gi, "start": a, "end": e, "carved": groups[gi], "n": len(lost[(gi, a, e)]),
                  "lost": [i - a for i in lost[(gi, a, e)]],
                  "best": best[n] if n < len(best) else None,
                  "fills": [{"fill": f, "p": round(p, 4), "word": (w or "").lstrip("§") or None}
                            for f, p, w in details.get(n, [])[:8]],
                  # the model's six best words, shown most probable first by their calibrated percentage
                  "words": sorted(({"word": w.lstrip("§"), "p": None if w == "<unk>" else round(cd[w], 4), "p_model": round(p, 4)}
                                   for cd in [cal_dist(words.get(n, {}), len(lost[(gi, a, e)]), whole[n])]
                                   for w, p in list(words.get(n, {}).items())[:6]),
                                  key=lambda x: (x["p"] is None, -(x["p"] or 0.0))),
                  "traces": user.get((gi, a, e))}
                 for n, (gi, a, e) in enumerate(gaps)],
        "open_gaps": [{"group": gi, "start": a, "end": e, "n": len(lost[(gi, a, e)])} for gi, a, e in runs
                      if (gi, a, e) not in fillable],
        "dating": {"epochs": [{"epoch": e, "label": EPOCH_LABEL[e], "p": round(dating[e], 4)} for e in rl.EPOCHS],
                   "calibrated": bool(d["T"]), "rundata": r.get("dating") or ""},
        "translation": _drafts(vocab, b),
    }
    if alt and len(at_rune) == len(text):
        out["boundaries"] = _boundaries(r, groups, gaps, best, words, read, spans, at_rune, trace_at, b, base, d)
    return out


_forms_lock = threading.Lock()
_forms: dict | None = None


def _forms_maps() -> dict:
    """Rundata's word forms for showing a reading: normalized word → commonest Old West Norse form (rg.ows_map over all
    inscriptions), and the names (words Rundata marks with a quotation mark). Display only; nothing is scored on it."""
    global _forms
    with _forms_lock:
        if _forms is None:
            d = _records()
            as_name, as_word = Counter(), Counter()  # a form is a name when Rundata writes it as one more often than not
            for r in d["recs"]:
                for t in re.findall(r'"?[^\s"„,.:;!?()\[\]…]+', r.get("normalization") or ""):
                    (as_name if t.startswith('"') else as_word)[rl.normtok(t.lstrip('"'))] += 1
            _forms = {"ows": rg.ows_map(d["recs"]), "names": {w for w, c in as_name.items() if c > as_word.get(w, 0)}}
        return _forms


def word_forms(reading: list[dict]) -> list[dict]:
    """The reading word by word in runic Swedish/Danish (as the model reads it) and in standard Old West Norse, names
    with a capital, '…' for a word not read; the words holding runes the model filled are marked (2026-11-20)."""
    f = _forms_maps()
    out = []
    for x in reading:
        if x.get("unknown"):
            out.append({"rsv": "…", "ows": "…", "filled": bool(x.get("filled")), "unknown": True})
            continue
        w = x["word"]
        name = bool(x.get("name")) or w in f["names"]
        cap = (lambda t: t[:1].upper() + t[1:]) if name else (lambda t: t)  # noqa: E731
        out.append({"rsv": cap(w), "ows": cap(f["ows"].get(w, w)), "filled": bool(x.get("filled")), "unknown": False})
    return out


def _boundaries(r, groups, gaps, best, words, read, spans, at_rune, trace_at, b, base, d):
    """Where a gap's word depends on a word boundary. Runic texts are often written without dividers, and the model then
    chooses where the words begin – and may borrow runes from a word it does not know (U Fv1971;212B: Víseti across
    Ragnví). For each of the editors' divisions into words (Rundata's main reading and its alternative, when they have
    the same runes and differ only in the boundaries) whose words around a gap differ from the model's, the text is read
    again with those boundaries – only where the model's word around a gap runs across one of the editors' boundaries,
    since reading the text again doubles the time; the gaps whose best word then changes are returned."""
    flat = "".join(groups)
    out, seen = [], set()
    for variant, tr in (("main", r["transliteration"]), ("alt", alternative_reading(r["transliteration"]))):
        if not tr:
            continue
        eg, eb = text_groups(tr, words=True)
        if "".join(eg) != flat or tuple(eg) in seen:
            continue
        seen.add(tuple(eg))
        eoff = _offsets(eg)
        theirs = [(s, s + len(g)) for s, g in zip(eoff, eg, strict=False)]
        cuts = set(eoff[1:])
        off = _offsets(groups)
        differ = []
        for n, ((gi, a, e), (ta, te)) in enumerate(zip(gaps, spans, strict=False)):
            fa, fe = off[gi] + a, off[gi] + e
            model_iv = {(at_rune[i], at_rune[j - 1] + 1) for i, j, _, _ in read if i < te and ta < j and j > i}
            # only where the model's word runs across a boundary the editors draw, borrowing runes from the next word
            if any(s < c < t for s, t in model_iv for c in cuts):
                differ.append((n, fa, fe, model_iv))
        if not differ:
            continue
        other = _read(r, eg, eb, b, None, base, d, trace_at=trace_at, alt=False)
        for n, fa, fe, model_iv in differ:
            og = next((g for g in other.get("gaps", []) if eoff[g["group"]] + g["start"] < fe and fa < eoff[g["group"]] + g["end"]), None)
            if not og or not og["words"] or not words.get(n):
                continue
            top_mine, top_theirs = max(words[n], key=words[n].get).lstrip("§"), og["words"][0]["word"]
            unknown = (top_mine == "<unk>", top_theirs == "<unk>")
            if all(unknown) or (not any(unknown) and rl.same_word(top_mine, top_theirs)):
                continue  # the same answer either way
            s0, s1 = min(s for s, _ in model_iv), max(t for _, t in model_iv)
            ew = sorted(_covering(theirs, fa, fe))
            out.append({"gap": n, "variant": variant, "model_runes": flat[s0:s1],
                        "model_fill": best[n] if n < len(best) else None,
                        "editor_runes": " ".join(flat[s:t] for s, t in ew), "best": og["best"],
                        "words": og["words"][:5]})
    return out
