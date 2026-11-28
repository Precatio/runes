"""Formelmodellen ("crib"): en omrangordning av sannolikhetsmodellens förslag till en lucka (textmodel-25-kandidat,
analysplaner/2026-11-28-formelmodellen-tm25.md, sha eb6d6962). Av som standard: inget här används om inte
scripts/runlm_restore_test.py körs med --formel.

Runstenens formel (*X ok Y ræistu stæin þennsi æftiR Z, faður sinn*) är en känd, sannolik klartext, som en "crib" i
kryptologin. Modellen lägger inte till några ord: den väger om appens tio bästa ord för en lucka med två inslag.

1. Platsen i formeln: P(ord | närmaste formelord till vänster eller höger, avståndet dit). Formelorden är de 30
   vanligaste orden (efter key(), alltså oavsett normalisering) i träningsstenarnas normaliserade text. Ligger två
   formelord lika nära på var sin sida vägs de lika (0,5 vardera). Avstånd över MAX_DIST ord räknas som MAX_DIST.
   Utjämning: P = (c(plats, ord) + BETA_POS · P_uni(ord)) / (c(plats) + BETA_POS), där P_uni är ordets andel i
   träningen med +0,5 för varje ord (även osedda).
2. Kongruensen: för verbformer i singular eller plural (VERB_PAIRS) mäts resarna före verbet: den sammanhängande raden
   av namn och ok/auk närmast före verbet ger antalet namn (0, 1, 2 eller fler) och om ok/auk står mellan två av
   dem. P(plural | mått) räknas ur träningsstenarnas text (namnen är Rundatas "-märkta ord), utjämnat mot
   träningens andel plural (A_AGREE). Inslaget är log P(formens numerus | mått) − log P(formens numerus): noll för
   ord som inte är sådana verbformer, och noll när måttet inte säger något.
   I provet läses texten av modellen själv; där räknas ett ord som namn (eller förslag på namn) om det är ett
   sammansatt namn (§) eller om ordet till minst hälften är namn i träningens text.
3. Sammanvägningen: villkorad logit över förslagen, u = β · [log p_app, log p_plats, kongruens], L2-straff
   λ/2 · ‖β − β₀‖² mot β₀ = (1, 0, 0), alltså mot appens egen rangordning: starkare regularisering ger en modell
   närmare appen (planens "enklare"). Sannolikheterna normeras om över de högst TOP förslagen. Vikterna skattas på
   simulerade luckor i veckets träningsstenar (sim_groups), aldrig på provstenarna.

Indata per lucka (appens tio bästa ord med sannolikhet och bästa fyllnad, modellens läsning av texten med appens
fyllnad och luckans plats i den) tas fram i maskeringsprovet (scripts/runlm_restore_test.py). De gamla app_f*.json
räcker inte för en efterbearbetning: de har bara sex ord per lucka och ingen läsning. Indata kan sparas
(--formel_cache), så att rutnätets inställningar bara gör om omrangordningen.

Verbparen är en uttrycklig lista över runstenarnas vanliga verb (formerna finns i Rundatas normaliseringar, se
VERB_PAIRS); de jämförs efter key(), så att ræisti/reisti eller gærði/gærþi räknas som samma form."""
import math
import random
import re
from collections import Counter, defaultdict

import numpy as np
from scipy.optimize import minimize

from src.runlm import key, normtok, sections

N_FORMULA = 30     # formelorden: de 30 vanligaste orden i träningen
MAX_DIST = 4       # avstånd till formelordet (i ord) räknas upp till 4; längre bort räknas som 4
BETA_POS = 10.0    # platsmodellens utjämning mot ordets andel i träningen
A_AGREE = 2.0      # kongruensens utjämning mot träningens andel plural
TOP = 10           # bara appens tio bästa förslag omrangordnas
ANCHOR_P = 0.3     # i modellens läsning: ord som läses med lägre sannolikhet räknas som okända (som context_cands)
NAME_SHARE = 0.5   # ett läst ord är ett namn om det till minst hälften är namn i träningens text
LOST = "<lost>"

# Verbformer i singular och plural: runstenarnas vanliga verb (resa, låta, göra, hugga, sätta, räta, märka, rista,
# lägga, vara, dö, fara, varda). Formerna är Rundatas normaliseringar; jämförelsen sker efter key().
VERB_PAIRS = [("ræisti", "ræistu"), ("ræisþi", "ræisþu"), ("let", "letu"), ("gærði", "gærðu"), ("hiogg", "hioggu"),
              ("satti", "sattu"), ("retti", "rettu"), ("markaði", "markaðu"), ("risti", "ristu"), ("lagði", "lagðu"),
              ("vaR", "vaRu"), ("do", "dou"), ("for", "foru"), ("varð", "urðu")]
NUMBER = {**{key(s): 0 for s, _ in VERB_PAIRS}, **{key(p): 1 for _, p in VERB_PAIRS}}
CONJ = {key("ok"), key("auk")}
# typerna i den beskrivande redovisningen (planen: verbens numerus, prepositioner, namn)
PREPOSITIONS = {key(w) for w in ("æftiR", "eptir", "aft", "æft", "at", "i", "a", "til", "um", "meðr", "með", "fyrir", "af",
                                 "undir", "yfir", "ifir", "a", "uR", "or", "fra", "við", "hia")}
FEATURES = {"pos": (0, 1), "agree": (0, 2), "both": (0, 1, 2)}
# the fields apply() adds to a row (everything else on the row is the app's, or the reranker's inputs)
OUTPUT_FIELDS = ("reachable", "word_formel", "word_ok_formel", "top_formel", "formel_changed", "p_word_formel",
                 "p_word_formel_renorm", "formel_probs", "word_ok_sw", "word_ok_formel_sw", "gap_type")
BETA0 = np.array([1.0, 0.0, 0.0])


def text_tokens(norm):
    """Rundatas normalisering som ordföljder (en per textavsnitt): [(key, är namn)], tokeniserad som runlm.norm_words
    men med namnens "-märke kvar; förlorad text (...) blir LOST, så att avstånden stämmer."""
    out = []
    for _, p in sections(norm or ""):
        s = re.sub(r"<([^>]*)>", r"\1", p)
        s = re.sub(r"(\S+)/\S+", r"\1", s)
        s = re.sub(r"\.\.\.+|…", f" {LOST} ", s)
        s = s.replace("[", "").replace("]", "").replace("(?)", "")
        seq = []
        for w in re.split(r"[\s,.;:!?]+", s):
            if w == LOST:
                seq.append((LOST, False))
            elif re.search(r"\w", w):
                seq.append((key(normtok(w.replace('"', ""))), w.startswith('"')))
        if seq:
            out.append(seq)
    return out


def evidence(before):
    """Resarna före ett verb: den sammanhängande raden av namn och ok/auk närmast före det. before: [(key, är namn)]
    i textens ordning. Ger '0', '1', '2+' eller '2+ok' (ok/auk mellan två namn)."""
    names, pending, between = 0, False, False
    for k, nm in reversed(before):
        if nm:
            between = between or pending
            names += 1
        elif k in CONJ and names:
            pending = True
        else:
            break
    return "0" if names == 0 else "1" if names == 1 else ("2+ok" if between else "2+")


def anchors(keys, i, is_anchor):
    """[(sammanhang, vikt)] för ordet på plats i: närmaste formelord till vänster (+avstånd) eller höger (−avstånd);
    lika nära på båda sidor ger båda med vikten 0,5; inget formelord alls ger (None, 1)."""
    left = next((i - j for j in range(i - 1, -1, -1) if is_anchor(j)), None)
    right = next((j - i for j in range(i + 1, len(keys)) if is_anchor(j)), None)
    if left is None and right is None:
        return [(None, 1.0)]
    out = []
    if left is not None and (right is None or left <= right):
        out.append(((keys[i - left], min(left, MAX_DIST)), 1.0))
    if right is not None and (left is None or right <= left):
        out.append(((keys[i + right], -min(right, MAX_DIST)), 1.0))
    return [(c, 1.0 / len(out)) for c, _ in out]


class Counts:
    """Platsmodellen och kongruensen, räknade ur en mängd inskrifters normaliserade text (veckets träningsstenar)."""

    def __init__(self, recs):
        self.signa = {r["signum"] for r in recs}
        seqs = [s for r in recs for s in text_tokens(r.get("normalization"))]
        self.uni, names = Counter(), Counter()
        for s in seqs:
            for k, nm in s:
                if k != LOST:
                    self.uni[k] += 1
                    names[k] += nm
        self.n_tok = sum(self.uni.values())
        self.name_share = {k: names[k] / n for k, n in self.uni.items() if names[k]}
        self.formula = [k for k, _ in sorted(self.uni.items(), key=lambda kv: (-kv[1], kv[0]))[:N_FORMULA]]
        fset = set(self.formula)
        self.pos, self.pos_tot = defaultdict(Counter), Counter()
        self.agr = defaultdict(Counter)
        for s in seqs:
            keys = [k for k, _ in s]
            for i, k in enumerate(keys):
                if k == LOST:
                    continue
                for c, wt in anchors(keys, i, lambda j: keys[j] in fset):
                    self.pos[c][k] += wt
                    self.pos_tot[c] += wt
                if k in NUMBER:
                    self.agr[evidence(s[:i])][NUMBER[k]] += 1
        tot = Counter()
        for c in self.agr.values():
            tot.update(c)
        self.p_plural = (tot[1] + 1.0) / (tot[0] + tot[1] + 2.0)

    def p_uni(self, k):
        return (self.uni.get(k, 0) + 0.5) / (self.n_tok + 0.5 * (len(self.uni) + 1))

    def logp_pos(self, k, ctxs):
        pu = self.p_uni(k)
        return math.log(sum(wt * (self.pos[c].get(k, 0.0) + BETA_POS * pu) / (self.pos_tot[c] + BETA_POS) for c, wt in ctxs))

    def p_num(self, num, ev):
        c = self.agr.get(ev, Counter())
        pl = (c[1] + A_AGREE * self.p_plural) / (c[0] + c[1] + A_AGREE)
        return pl if num == 1 else 1.0 - pl

    def agree(self, k, ev):
        if k not in NUMBER:
            return 0.0
        n = NUMBER[k]
        return math.log(self.p_num(n, ev)) - math.log(self.p_plural if n == 1 else 1.0 - self.p_plural)

    def is_name(self, w):
        return bool(w) and (w.startswith("§") or self.name_share.get(key(w), 0.0) >= NAME_SHARE)

    def reading(self, ctx):
        """Modellens läsning [(ord, sannolikhet)] som [(key, är namn)]; osäkra och okända ord blir LOST."""
        return [((key(w), self.is_name(w)) if (w and w != "<unk>" and p >= ANCHOR_P) else (LOST, False)) for w, p in ctx]

    def features(self, words, ctx, gi):
        """[[log p_app, log p_plats, kongruens]] för förslagen words [(ord, p, …)] i luckan på plats gi i läsningen
        ctx [(ord, sannolikhet)]."""
        toks = self.reading(ctx)
        keys = [k for k, _ in toks]
        fset = set(self.formula)
        ctxs = anchors(keys, gi, lambda j: j != gi and keys[j] in fset)
        ev = evidence(toks[:gi])
        return [[math.log(max(float(p), 1e-12)), self.logp_pos(key(w), ctxs), self.agree(key(w), ev)] for w, p, *_ in words]


def sim_groups(train_signa, n_groups, per, seed):
    """Stenarna för de simulerade luckorna: n_groups disjunkta grupper om högst per stenar, dragna ur veckets
    träningsstenar (train_signa, i den ordning maskeringsprovet har dem). Varje grupp hålls utanför sin egen
    inre modell, så att appens sannolikheter för dess luckor är lika ärliga som provets."""
    s = list(train_signa)
    random.Random(seed).shuffle(s)
    return [s[i * per:(i + 1) * per] for i in range(n_groups) if s[i * per:(i + 1) * per]]


def fit(data, feats, l2):
    """β för den villkorade logiten. data: [(X, rätt)] med X: förslag × 3 inslag och rätt: index för det rätta
    ordet. Minimerar Σ −log softmax(Xβ)[rätt] + λ/2 · ‖β − β₀‖² över de valda inslagen."""
    cols = list(FEATURES[feats])
    b0 = BETA0[cols]
    data = [(np.asarray(X, dtype=float)[:, cols], y) for X, y in data if len(X) >= 2]
    if not data:
        return BETA0.copy()

    def f(b):
        nll, g = 0.5 * l2 * float((b - b0) @ (b - b0)), l2 * (b - b0)
        for X, y in data:
            u = X @ b
            m = u.max()
            e = np.exp(u - m)
            z = e.sum()
            nll += m + math.log(z) - u[y]
            g = g + X.T @ (e / z) - X[y]
        return nll, g

    res = minimize(f, b0, jac=True, method="L-BFGS-B")
    beta = BETA0.copy() * 0.0
    beta[cols] = res.x
    return beta


def rerank_probs(X, beta):
    u = np.asarray(X, dtype=float) @ beta
    e = np.exp(u - u.max())
    return e / e.sum()


def gap_type(gold, is_name):
    """Luckans typ i den beskrivande redovisningen, efter det rätta ordet."""
    k = key(gold or "")
    return "verbens numerus" if k in NUMBER else "preposition" if k in PREPOSITIONS else "namn" if is_name else "övrigt"


def apply(row, q, same_word):
    """Fälten för formelmodellens val på en provrad (row har appens fält och words10). q: omrangordnade
    sannolikheter över row['words10']. Väljs appens första ord ändras inget i valet (ordet, rätt/fel, fyllnaden)."""
    w10 = row.get("words10") or []
    if not w10:
        j, s = None, 0.0
    else:
        j, s = int(np.argmax(q)), sum(float(p) for _, p, *_ in w10)
    if not j:  # appens första ord (eller inga förslag): appens val står kvar
        word, ok, top = row["word"], row["word_ok"], row["top"]
    else:
        word, ok, top = w10[j][0], bool(w10[j][2]), w10[j][3]
    g = row["gold_word"]
    sw = lambda w, o: bool(o) or bool(w and w != "<unk>" and same_word(w, g))  # noqa: E731
    row.update({"reachable": any(o for _, _, o, *_ in w10), "word_formel": word, "word_ok_formel": bool(ok), "top_formel": top,
                "formel_changed": bool(j),
                # sannolikheten för valet: omnormerad över de tio, gånger de tios andel hos appen (så att massan
                # utanför dem fortfarande räknas som osäkerhet), och enbart omnormerad över de tio
                "p_word_formel": float(q[j] * s) if w10 else row["p_word"],
                "p_word_formel_renorm": float(q[j]) if w10 else row["p_word"],
                "formel_probs": [[w, round(float(x), 6)] for (w, *_), x in zip(w10, q, strict=False)] if w10 else [],
                "word_ok_sw": sw(row["word"], row["word_ok"]), "word_ok_formel_sw": sw(word, ok),
                "gap_type": gap_type(g, row.get("is_name"))})
    return row


def rerank_fold(test_rows, sim_rows, train_recs, groups, feats, l2, same_word):
    """Vikterna skattas på de simulerade luckorna (sim_rows, med fältet grp: gruppens index i groups), med platsmodell
    och kongruens räknade utan gruppens stenar; sedan omrangordnas provets luckor med räkningarna ur hela
    träningen (train_recs). Inget från provstenarna används: train_recs och groups får inte innehålla dem."""
    counts, beta, meta = fit_fold({x["sig"] for x in test_rows}, sim_rows, train_recs, groups, feats, l2)
    for x in test_rows:
        w10 = x.get("words10") or []
        q = rerank_probs(counts.features(w10, x["ctx"], x["gap_ix"]), beta) if w10 else np.array([])
        apply(x, q, same_word)
    return meta


def fit_fold(test_signa, sim_rows, train_recs, groups, feats, l2):
    """Vikterna β ur de simulerade luckorna (som i rerank_fold) och räkningarna ur hela träningen, för att omrangordna
    provluckor (test_signa: provstenarna, som inte får finnas bland träningens texter eller grupperna). Ger (counts,
    β, beskrivning); scripts/runlm_documented_test.py --formel använder den för de dokumenterade luckorna."""
    counts = Counts(train_recs)
    # the leak rule: no test stone among the texts counted, nor among the stones of the simulated gaps
    assert not set(test_signa) & counts.signa, "en provsten bland träningens texter"
    assert all(set(sigs) <= counts.signa for sigs in groups), "en simulerad lucka utanför träningsstenarna"
    assert all(x["sig"] in groups[x["grp"]] for x in sim_rows), "en simulerad lucka utanför sin grupp"
    inner = {g: Counts([r for r in train_recs if r["signum"] not in set(sigs)]) for g, sigs in enumerate(groups)}
    data, n_reach = [], 0
    for x in sim_rows:
        w10 = x.get("words10") or []
        y = next((i for i, (_, _, o, *_) in enumerate(w10) if o), None)
        if y is None:
            continue
        n_reach += 1
        data.append((inner[x["grp"]].features(w10, x["ctx"], x["gap_ix"]), y))
    beta = fit(data, feats, l2)
    return counts, beta, {"beta": [round(float(b), 6) for b in beta], "n_sim": len(sim_rows), "n_sim_reachable": n_reach,
            "formula_words": counts.formula, "p_plural": round(counts.p_plural, 4),
            "agree_counts": {ev: [c[0], c[1]] for ev, c in sorted(counts.agr.items())}}
