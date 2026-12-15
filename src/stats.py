"""Statistik för huggspårsmätningar: osäkerhet, jämförelse, klustring och attribuering.

Allt är deterministiskt och reproducerbart (fast slumpfrö för permutationstester).
"""
from __future__ import annotations

import math

import numpy as np
# scipy.stats and scipy.cluster are imported where they are used: scipy.stats alone takes about a second to import, which
# every start of the analysis engine would otherwise pay

# Mått som ingår i flervariabelanalyserna (samma ordning överallt)
METRICS = ["apex_vinkel_deg", "asymmetri_deg", "spårdjup_mm", "spårbredd_mm",
           "djup_bredd_kvot", "bottenradie_mm", "ytråhet_mm"]
METRIC_LABELS = {
    "apex_vinkel_deg": "V-vinkel (°)",
    "asymmetri_deg": "Asymmetri (°)",
    "spårdjup_mm": "Spårdjup (mm)",
    "spårbredd_mm": "Spårbredd (mm)",
    "djup_bredd_kvot": "Djup/bredd",
    "bottenradie_mm": "Bottenradie (mm)",
    "ytråhet_mm": "Ytråhet (mm)",
}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95 % konfidensintervall för en andel (Wilson); rimligt även för 20 av 20. Utan data (n = 0) är andelen okänd,
    så intervallet är hela 0–1."""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, centre - half), min(1.0, centre + half)


def _clean(values) -> np.ndarray:
    arr = np.asarray([v for v in values if v is not None], dtype=float)
    return arr[np.isfinite(arr)]


def summarize(values) -> dict:
    """Medelvärde, standardavvikelse, n och 95 % konfidensintervall (t-fördelning)."""
    arr = _clean(values)
    n = int(arr.size)
    if n == 0:
        return {"n": 0, "mean": None, "sd": None, "ci95": None, "min": None, "max": None}
    mean = float(arr.mean())
    sd = float(arr.std(ddof=1)) if n > 1 else 0.0
    if n > 1:
        from scipy import stats as sps
        half = float(sps.t.ppf(0.975, n - 1) * sd / math.sqrt(n))
        ci = [mean - half, mean + half]
    else:
        ci = None
    return {"n": n, "mean": mean, "sd": sd, "ci95": ci, "min": float(arr.min()), "max": float(arr.max())}


def summarize_slices(slices: list[dict]) -> dict:
    return {m: summarize([s.get(m) for s in slices]) for m in METRICS}


def icc_oneway(groups: list[np.ndarray]) -> float | None:
    """Intraklasskorrelation ICC(1) ur envägs-ANOVA, för grupper av olika storlek."""
    groups = [g for g in groups if len(g) > 0]
    k, N = len(groups), sum(len(g) for g in groups)
    if k < 2 or N <= k:
        return None
    grand = np.concatenate(groups).mean()
    msb = sum(len(g) * (g.mean() - grand) ** 2 for g in groups) / (k - 1)
    msw = sum(((g - g.mean()) ** 2).sum() for g in groups) / (N - k)
    n0 = (N - sum(len(g) ** 2 for g in groups) / N) / (k - 1)
    denom = msb + (n0 - 1) * msw
    return float((msb - msw) / denom) if denom > 0 else None


def summarize_by_rune(slices: list[dict], key: str = "rune_id") -> dict:
    """Stenens mått med runan som enhet (se METHODS.md, 3).

    Snitt i samma runa är inte oberoende – de delar ristarens slag, verktyg och vittring – så
    medelvärdet och konfidensintervallet räknas på runornas medelvärden (n = antal runor).
    ICC anger hur stor del av spridningen som ligger mellan runor."""
    by: dict = {}
    for s in slices:
        if s.get(key) is not None:
            by.setdefault(s[key], []).append(s)
    out = {}
    for m in METRICS:
        groups = [_clean([s.get(m) for s in ss]) for ss in by.values()]
        groups = [g for g in groups if g.size]
        res = summarize([float(g.mean()) for g in groups])
        res["n_slices"] = int(sum(g.size for g in groups))
        res["icc"] = icc_oneway(groups)
        out[m] = res
    return {"n_runes": len(by), "metrics": out}


# Utökade bergartsrobusta form- och handmått (groove-8)
EXTENDED_METRICS = ["fyllnadsgrad", "breddkvot_75_25", "asymmetri_riktad_deg"]
EXTENDED_LABELS = {
    "fyllnadsgrad": "Fyllnadsgrad (Area/(b·d))",
    "breddkvot_75_25": "Breddkvot (w₇₅/w₂₅)",
    "asymmetri_riktad_deg": "Riktad asymmetri (°)",
}


def hand_profile(slices: list[dict], key: str = "rune_id") -> dict:
    """Bergartsrobust handprofil ur snitt och runor (groove-8): profilform (fyllnadsgrad, breddkvot),
    riktad mejsellutning, stav-kontra-bistav-kontrast, jämnhet mellan runor (CV) och huggrytm längs streck."""
    with_rune = [s for s in slices if s.get(key) is not None]
    use_runes = bool(slices) and len(with_rune) >= 0.8 * len(slices)

    def _agg(metric: str) -> dict:
        if use_runes:
            by: dict = {}
            for s in with_rune:
                v = s.get(metric)
                if isinstance(v, (int, float)) and math.isfinite(v):
                    by.setdefault(s[key], []).append(float(v))
            return summarize([float(np.mean(vs)) for vs in by.values()])
        return summarize([s.get(metric) for s in slices])

    # Stav vs bistav contrast (from stroke_type set by groove-7/8)
    staves = [s for s in slices if s.get("stroke_type") == "stav"]
    bistavar = [s for s in slices if s.get("stroke_type") == "bistav"]
    sd_s = _clean([s.get("spårdjup_mm") for s in staves])
    sd_b = _clean([s.get("spårdjup_mm") for s in bistavar])
    sa_s = _clean([s.get("apex_vinkel_deg") for s in staves])
    sa_b = _clean([s.get("apex_vinkel_deg") for s in bistavar])
    sb_depth_ratio = (float(sd_b.mean() / sd_s.mean())
                      if sd_s.size >= 3 and sd_b.size >= 3 and sd_s.mean() > 0 else None)
    sb_angle_diff = (float(sa_b.mean() - sa_s.mean())
                     if sa_s.size >= 3 and sa_b.size >= 3 else None)

    # Regularity across runes (or staves): CV of rune-level depth
    depth_sum = _agg("spårdjup_mm")
    depth_cv = (float(depth_sum["sd"] / depth_sum["mean"])
                if depth_sum["n"] >= 3 and depth_sum["mean"] and depth_sum["mean"] > 0 else None)

    # Longitudinal pecking rhythm along strokes (median within-stroke depth CV for strokes with >= 3 slices)
    by_stroke: dict = {}
    for s in slices:
        sid = s.get("stroke_id")
        d = s.get("spårdjup_mm")
        if sid is not None and isinstance(d, (int, float)) and math.isfinite(d):
            by_stroke.setdefault(sid, []).append(float(d))
    stroke_cvs = [float(np.std(ds, ddof=1) / np.mean(ds))
                  for ds in by_stroke.values() if len(ds) >= 3 and np.mean(ds) > 0]
    pecking_cv = float(np.median(stroke_cvs)) if stroke_cvs else None

    return {
        "unit": "runa" if use_runes else "snitt",
        "fyllnadsgrad": _agg("fyllnadsgrad"),
        "breddkvot_75_25": _agg("breddkvot_75_25"),
        "asymmetri_riktad_deg": _agg("asymmetri_riktad_deg"),
        "stav_bistav_depth_ratio": round(sb_depth_ratio, 4) if sb_depth_ratio is not None else None,
        "stav_bistav_angle_diff_deg": round(sb_angle_diff, 2) if sb_angle_diff is not None else None,
        "depth_cv": round(depth_cv, 4) if depth_cv is not None else None,
        "pecking_cv": round(pecking_cv, 4) if pecking_cv is not None else None,
        "n_staves": int(sd_s.size),
        "n_bistavar": int(sd_b.size),
        "n_strokes_rhythm": len(stroke_cvs),
    }


def permutation_test(a, b, n_perm: int = 5000, seed: int = 0) -> dict:
    """Tvåsidigt permutationstest för skillnad i medelvärde mellan två stickprov."""
    a, b = _clean(a), _clean(b)
    if a.size < 2 or b.size < 2:
        return {"p_value": None, "diff": None, "note": "Minst två snitt per sten krävs."}
    rng = np.random.default_rng(seed)
    na, nb = a.size, b.size
    observed = abs(a.mean() - b.mean())
    pooled = np.concatenate([a, b])
    total = float(pooled.sum())
    scale = 1.0 / na + 1.0 / nb
    shift = total / nb
    hits = 0
    batch = 500
    for start in range(0, n_perm, batch):
        m = min(batch, n_perm - start)
        perm = rng.permuted(np.broadcast_to(pooled, (m, pooled.size)), axis=1)
        diffs = np.abs(perm[:, :na].sum(axis=1) * scale - shift)
        hits += int(np.sum(diffs >= observed - 1e-12))
    pooled_sd = math.sqrt(((na - 1) * a.var(ddof=1) + (nb - 1) * b.var(ddof=1)) / (na + nb - 2))
    return {
        "p_value": (hits + 1) / (n_perm + 1),
        "diff": float(a.mean() - b.mean()),
        "effect_size_d": float((a.mean() - b.mean()) / pooled_sd) if pooled_sd > 0 else None,
    }


def multivariate_permutation_test(A: np.ndarray, B: np.ndarray, n_perm: int = 5000, seed: int = 0) -> dict:
    """Permutationstest på avståndet mellan standardiserade medelvektorer (alla mått samtidigt)."""
    A, B = np.asarray(A, float), np.asarray(B, float)
    if len(A) < 2 or len(B) < 2:
        return {"p_value": None, "note": "Minst två snitt per sten krävs."}
    X = np.vstack([A, B])
    sd = X.std(axis=0, ddof=1)
    sd[sd == 0] = 1.0
    Z = (X - X.mean(axis=0)) / sd
    na, nb = len(A), len(B)
    N = len(Z)
    scale = 1.0 / na + 1.0 / nb
    observed = float(np.linalg.norm(Z[:na].mean(axis=0) - Z[na:].mean(axis=0)))
    rng = np.random.default_rng(seed)
    base = np.arange(N)
    hits = 0
    batch = 500
    for start in range(0, n_perm, batch):
        m = min(batch, n_perm - start)
        idx = rng.permuted(np.broadcast_to(base, (m, N)), axis=1)[:, :na]
        # Z is mean-centred, so mean(A) - mean(B) = sum(A) * (1/na + 1/nb)
        dists = np.linalg.norm(Z[idx].sum(axis=1), axis=1) * scale
        hits += int(np.sum(dists >= observed - 1e-12))
    return {"p_value": (hits + 1) / (n_perm + 1), "distance": observed}


def compare_stones(slices_a: list[dict], slices_b: list[dict], metrics=METRICS) -> dict:
    """Jämför två stenars snittmätningar mått för mått och samlat."""
    per_metric = []
    for m in metrics:
        a = [s.get(m) for s in slices_a]
        b = [s.get(m) for s in slices_b]
        per_metric.append({"metric": m, "label": METRIC_LABELS.get(m, m),
                           "a": summarize(a), "b": summarize(b), **permutation_test(a, b)})
    usable = [m for m in metrics
              if all(s.get(m) is not None for s in slices_a + slices_b)]
    A = np.array([[s[m] for m in usable] for s in slices_a]) if usable else np.empty((0, 0))
    B = np.array([[s[m] for m in usable] for s in slices_b]) if usable else np.empty((0, 0))
    overall = multivariate_permutation_test(A, B) if usable else {"p_value": None}
    # Bonferroni-justering för antalet enskilda test
    k = sum(1 for r in per_metric if r["p_value"] is not None)
    for r in per_metric:
        r["p_adjusted"] = min(1.0, r["p_value"] * k) if r["p_value"] is not None else None
    return {
        "per_metric": per_metric,
        "overall": {**overall, "metrics_used": usable},
        "interpretation": interpret_comparison(overall.get("p_value")),
    }


def interpret_comparison(p) -> str:
    if p is None:
        return "För få snitt för ett test."
    if p < 0.01:
        return ("Tydlig skillnad i huggteknik (p < 0,01). Talar emot samma verktyg/hand, "
                "men vittring, stenart och skanningskvalitet kan också ge skillnader.")
    if p < 0.05:
        return "Viss skillnad i huggteknik (p < 0,05). Tolka försiktigt."
    return ("Ingen påvisbar skillnad (p ≥ 0,05). Det är förenligt med samma hand, "
            "men bevisar det inte – många ristare kan ha liknande teknik.")


def standardize(X: np.ndarray):
    X = np.asarray(X, float)
    mu = X.mean(axis=0)
    sd = X.std(axis=0, ddof=1) if len(X) > 1 else np.ones(X.shape[1])
    sd[sd == 0] = 1.0
    return (X - mu) / sd, mu, sd


def ward_clustering(labels: list[str], X: np.ndarray) -> dict:
    """Hierarkisk klustring (Ward, euklidiska avstånd på standardiserade variabler),
    som i Kitzler Åhfeldts analyser av huggteknik."""
    if len(labels) < 3:
        return {"note": "Minst tre stenar krävs för klustring."}
    from scipy.cluster.hierarchy import dendrogram, linkage
    Z, _, _ = standardize(X)
    L = linkage(Z, method="ward", metric="euclidean")
    dn = dendrogram(L, labels=labels, no_plot=True)
    return {
        "linkage": L.tolist(),
        "order": dn["ivl"],
        "icoord": dn["icoord"],
        "dcoord": dn["dcoord"],
    }


def _shrunk_cov(Z: np.ndarray, shrink: float = 0.2) -> np.ndarray:
    p = Z.shape[1]
    if len(Z) < 2:
        return np.eye(p)
    S = np.cov(Z, rowvar=False)
    return (1 - shrink) * S + shrink * np.eye(p) * np.trace(S) / p


def _family_offsets(items: list[tuple[str, str | None, np.ndarray]], shrink_n: float = 1.0) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Empirical-Bayes rock-family offsets (family mean − global mean), shrunk towards 0 for small families."""
    g_mu = np.mean([v for _, _, v in items], axis=0)
    offsets: dict[str, np.ndarray] = {}
    for fam in {f for _, f, _ in items if f}:
        vs = [v for _, f, v in items if f == fam]
        w = len(vs) / (len(vs) + shrink_n)
        offsets[fam] = w * (np.mean(vs, axis=0) - g_mu)
    return g_mu, offsets


def attribute(reference: list[dict], query: list[float], min_per_group: int = 2,
              residualize_material: bool = False, query_family: str | None = None) -> dict:
    """Rangordnar grupper (t.ex. ristare) efter Mahalanobisavstånd från en sten.

    reference: [{"group": "Balle", "label": "U 729", "values": [..METRICS..], "family": ...}, ...]
    Använder poolad, krympt kovarians på standardiserade data. Grupper med färre än
    min_per_group stenar tas inte med. Med residualize_material=True dras bergartsfamiljens
    krympta medelvärde bort (läckagefritt i varje LOO-steg). Returnerar även korsvaliderad träffsäkerhet."""
    groups, families = {}, {}
    for r in reference:
        groups.setdefault(r["group"], []).append(r["values"])
        families.setdefault(r["group"], []).append(r.get("family"))
    groups = {g: v for g, v in groups.items() if len(v) >= min_per_group}
    families = {g: families[g] for g in groups}
    if len(groups) < 2:
        return {"ranking": [], "evaluation": None,
                "note": f"Referenskorpusen har för få ristare med minst {min_per_group} uppmätta stenar."}

    q_vec = np.asarray(query, float)
    work_groups = groups
    if residualize_material:
        items = [(g, f, np.asarray(v, float)) for g in groups for v, f in zip(groups[g], families[g], strict=False)]
        _, offsets = _family_offsets(items)
        zero = np.zeros_like(q_vec)
        work_groups = {
            g: [np.asarray(v, float) - offsets.get(f, zero) for v, f in zip(groups[g], families[g], strict=False)]
            for g in groups
        }
        q_vec = q_vec - offsets.get(query_family, zero)

    all_rows = np.array([v for vals in work_groups.values() for v in vals], float)
    _, mu, sd = standardize(all_rows)
    zq = (q_vec - mu) / sd
    pooled = np.vstack([(np.array(v) - mu) / sd - ((np.array(v) - mu) / sd).mean(axis=0) for v in work_groups.values()])
    inv = np.linalg.pinv(_shrunk_cov(pooled))

    ranking = []
    for g, vals in work_groups.items():
        centre = ((np.array(vals) - mu) / sd).mean(axis=0)
        d = zq - centre
        ranking.append({"group": g, "n": len(vals), "distance": float(math.sqrt(max(0.0, d @ inv @ d)))})
    ranking.sort(key=lambda r: r["distance"])
    return {"ranking": ranking, "evaluation": evaluate_loo(groups, families, residualize_material=residualize_material)}


def material_baseline(labels: list[str], families: list) -> float | None:
    """Träffsäkerheten för en gissare som bara känner bergarten: lämna-en-ute, den vanligaste ristaren bland de övriga
    stenarna i samma bergartsfamilj. Ristare och bergart hänger ihop (en ristare högg ofta i traktens sten), så den
    här nivån är den träffsäkerhet huggtekniken måste överträffa för att säga något om handen. None när bergart saknas
    för alla stenar."""
    known = [(g, f) for g, f in zip(labels, families, strict=False) if f]
    if len(known) < 2:
        return None
    hits = 0
    for i, (g, f) in enumerate(zip(labels, families, strict=False)):
        pool = [h for j, (h, f2) in enumerate(zip(labels, families, strict=False)) if j != i and f and f2 == f]
        if not pool:
            pool = [h for j, h in enumerate(labels) if j != i]
        hits += max(sorted(set(pool)), key=pool.count) == g  # sorterat: lika antal avgörs lika varje gång
    return hits / len(labels)


def reliability(ev: dict | None) -> float:
    """Träffsäkerhet över den strängare av två nollnivåer: slumpen (1/antal ristare) och materialgissaren.
    (träff − nivå)/(1 − nivå); 0 när metoden inte är bättre än nivån."""
    if not ev:
        return 0.0
    base = max(ev.get("chance_top1") or 0.0, ev.get("material_top1") or 0.0)
    if base >= 1:
        return 0.0
    return max(0.0, (ev["top1_accuracy"] - base) / (1 - base))


def evaluate_loo(groups: dict[str, list], families: dict[str, list] | None = None,
                 residualize_material: bool = False) -> dict:
    """Lämna-en-ute-korsvalidering av närmaste-centroid-klassificering (Mahalanobis). families: bergartsfamilj per
    sten i samma ordning som groups, för materialgissarens nivå (material_top1) och valfri bergartsresidualisering."""
    fam_list = [f for g in groups for f in (families or {}).get(g, [None] * len(groups[g]))]
    items = [(g, f, np.array(v, float))
             for (g, v), f in zip([(g, v) for g, vals in groups.items() for v in vals], fam_list, strict=False)]
    if len(items) < 4:
        return None
    correct1 = correct3 = 0
    for i, (true_g, true_f, x) in enumerate(items):
        train = [items[j] for j in range(len(items)) if j != i]
        if residualize_material:
            _, offsets = _family_offsets(train)
            zero = np.zeros_like(x)
            rest: dict[str, list[np.ndarray]] = {}
            for g, f, v in train:
                rest.setdefault(g, []).append(v - offsets.get(f, zero))
            x_eval = x - offsets.get(true_f, zero)
        else:
            rest = {}
            for g, _, v in train:
                rest.setdefault(g, []).append(v)
            x_eval = x
        rest = {g: v for g, v in rest.items() if len(v) >= 1}
        rows = np.array([v for vals in rest.values() for v in vals])
        _, mu, sd = standardize(rows)
        pooled = np.vstack([((np.array(v) - mu) / sd) - ((np.array(v) - mu) / sd).mean(axis=0) for v in rest.values()])
        inv = np.linalg.pinv(_shrunk_cov(pooled))
        zx = (x_eval - mu) / sd
        dists = sorted(
            (float((zx - ((np.array(v) - mu) / sd).mean(axis=0)) @ inv @ (zx - ((np.array(v) - mu) / sd).mean(axis=0))), g)
            for g, v in rest.items()
        )
        order = [g for _, g in dists]
        correct1 += order[0] == true_g
        correct3 += true_g in order[:3]
    n = len(items)
    n_groups = len(groups)
    return {
        "n_stones": n,
        "n_groups": n_groups,
        "top1_accuracy": correct1 / n,
        "top3_accuracy": correct3 / n,
        "chance_top1": 1 / n_groups,
        "material_top1": material_baseline([g for g, _, _ in items], fam_list) if families else None,
        "residualized_material": bool(residualize_material),
        "method": ("Lämna-en-ute, närmaste centroid (Mahalanobis, poolad krympt kovarians"
                   + (", bergartsresidualiserad)" if residualize_material else ")")),
    }
