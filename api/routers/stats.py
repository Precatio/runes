"""Statistik över huggspårsmätningar: jämförelse, klustring och korpusbaserad attribuering."""
from typing import Optional

import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from api.rundata import store
from src.stats import METRICS, attribute, hand_profile, summarize_by_rune, summarize_slices, ward_clustering

router = APIRouter()


class Stone(BaseModel):
    label: str
    signum: Optional[str] = None
    feature_type: Optional[str] = None
    slices: list[dict] = Field(default_factory=list)
    means: Optional[dict] = None
    provenance: Optional[dict] = None  # method version, protocol, parameters of the measurement


class CompareRequest(BaseModel):
    a: Stone
    b: Stone
    # The shared measurement corpus [{signum, feature_type, means, method_version}], for the reference scale
    corpus: list[dict] = Field(default_factory=list)


class ClusterRequest(BaseModel):
    stones: list[Stone]


class AttributeRequest(BaseModel):
    query: Stone
    reference: list[Stone]
    min_per_carver: int = 2
    residualize_material: bool = False


def _means(stone: Stone) -> Optional[list[float]]:
    src = stone.means
    if not src and stone.slices:
        from src.stone_compare import units
        us, _ = units(stone.slices)
        src = {m: float(np.mean([u[m] for u in us if u.get(m) is not None]))
               if any(u.get(m) is not None for u in us) else None for m in METRICS}
    if not src or any(src.get(m) is None for m in METRICS):
        return None
    return [float(src[m]) for m in METRICS]


def carver_label(signum: Optional[str]) -> Optional[str]:
    """Ristare enligt Rundata, om exakt en säker signerad/attribuerad ristare finns."""
    if not signum:
        return None
    rec = store().get(signum)
    if not rec:
        return None
    cs = [c for c in rec["carvers"] if c["kind"] in ("S", "A") and not c["uncertain"]]
    return cs[0]["name"] if len(cs) == 1 else None


class SummarizeRequest(BaseModel):
    slices: list[dict]
    meta_stone: str = "Granit"
    meta_weathering: str = "Låg"


@router.post("/summarize")
def summarize(req: SummarizeRequest):
    """Sammanfattning (medel, SD, n, 95 % KI) och verktygsheuristik för ett urval snitt; när snitten bär runnummer
    (rune_id, till exempel runor markerade för hand) även måtten med runan som enhet (src/stats.summarize_by_rune)."""
    from api.routers.threed import tool_heuristic

    slices = [s for s in req.slices if all(isinstance(s.get(m), (int, float)) for m in METRICS)]
    if not slices:
        raise HTTPException(status_code=400, detail="Urvalet innehåller inga mätbara snitt.")
    summary = summarize_slices(slices)
    means = {m: summary[m]["mean"] for m in METRICS}
    runes = {s.get("rune_id") for s in slices if s.get("rune_id") is not None}
    return {"summary": summary, "means": means, "n": len(slices),
            "rune_summary": summarize_by_rune(slices) if len(runes) >= 2 else None,
            "hand_profile": hand_profile(slices),
            "tool_heuristic": tool_heuristic(means["apex_vinkel_deg"], req.meta_stone, req.meta_weathering)}


class RecomputeRequest(BaseModel):
    profiles: list[dict]


@router.post("/recompute")
def recompute(req: RecomputeRequest):
    """Räknar om sparade råprofiler med den aktuella mätmetoden."""
    from api.config import METHOD_VERSION
    from src.slice_analysis import calculate_v_angle

    if len(req.profiles) > 2000:
        raise HTTPException(status_code=400, detail="Högst 2 000 profiler per anrop.")
    slices, failed = [], 0
    for p in req.profiles:
        try:
            x, z = np.asarray(p["x"], float), np.asarray(p["z"], float)
            order = np.argsort(x)
            res = calculate_v_angle(x[order], z[order])
            if not all(np.isfinite(res[k]) for k in METRICS):
                raise ValueError
            slices.append({k: float(res[k]) for k in METRICS} | {"fit_r2": float(res["fit_r2"])})
        except Exception:
            slices.append(None)
            failed += 1
    ok = [s for s in slices if s]
    return {"method_version": METHOD_VERSION, "slices": slices, "failed": failed,
            "summary": summarize_slices(ok) if ok else None}


@router.post("/compare")
def compare(req: CompareRequest):
    """Två stenar jämförda: huggspåren med runan som enhet, en referensskala ur mätkorpusen, kontroll av
    jämförbarheten och – om båda har signum – ristare, stil, avstånd, stavning och språkdrag (METHODS.md 4)."""
    from api.config import METHOD_VERSION
    from api.routers.orthography import model as orthography_model
    from src import stone_compare as sc, stone_dimensions
    if len(req.a.slices) < 2 or len(req.b.slices) < 2:
        raise HTTPException(status_code=400, detail="Varje sten behöver minst två snitt för att kunna jämföras.")
    ga = sc.groove_comparison(req.a.slices, req.b.slices)
    rec_a = store().get(req.a.signum) if req.a.signum else None
    rec_b = store().get(req.b.signum) if req.b.signum else None
    checks = sc.comparability(req.a.model_dump(), req.b.model_dump(), ga, rec_a, rec_b)
    ft = req.a.feature_type if req.a.feature_type == req.b.feature_type else None
    # parets gemensamma bergartsfamilj, och korpusstenarnas, ur Rundatas materialuppgift (src/geology.FAMILIES)
    from src import geology
    fam = lambda rec: geology.families((rec or {}).get("material") or "")  # noqa: E731
    pair_families = fam(rec_a) & fam(rec_b)
    material_of = lambda signum: fam(store().get(signum) if signum else None)  # noqa: E731
    ref = sc.reference_scale(ga["means"][0], ga["means"][1], req.corpus, carver_label, ft, METHOD_VERSION,
                             material_of=material_of, pair_families=pair_families or None)
    ctx = None
    if rec_a and rec_b and rec_a["signum"] != rec_b["signum"]:
        m = orthography_model()
        ctx = sc.context(rec_a, rec_b, m, m.names, stone_dimensions.lookup)
    concl = sc.conclusion(ga, ref, checks, ctx)
    return {**ga, "a": req.a.label, "b": req.b.label, "comparability": checks, "reference": ref, "context": ctx,
            "conclusion": concl, "interpretation": concl[0],
            "warnings": [c["text"] for c in checks if c["ok"] is False]}


@router.post("/cluster")
def cluster(req: ClusterRequest):
    rows, labels = [], []
    for s in req.stones:
        m = _means(s)
        if m:
            rows.append(m)
            labels.append(s.label)
    if len(rows) < 3:
        raise HTTPException(status_code=400, detail="Minst tre stenar med fullständiga mätvärden krävs.")
    return {**ward_clustering(labels, np.array(rows)),
            "method": "Ward, euklidiska avstånd på standardiserade medelvärden per sten"}


@router.post("/attribute")
def attribute_endpoint(req: AttributeRequest):
    q = _means(req.query)
    if not q:
        raise HTTPException(status_code=400, detail="Stenen saknar fullständiga mätvärden.")
    reference, skipped = [], 0
    for s in req.reference:
        # Stenen själv får inte ingå i sin egen referens
        if req.query.signum and s.signum and store().get(s.signum) is store().get(req.query.signum):
            continue
        if req.query.feature_type and s.feature_type and s.feature_type != req.query.feature_type:
            continue
        label = carver_label(s.signum)
        m = _means(s)
        if not label or not m:
            skipped += 1
            continue
        from src.synthesis import material_family
        reference.append({"group": label, "label": s.label, "values": m,
                          "family": material_family(store().get(s.signum)) if s.signum else None})
    from src.synthesis import material_family
    query_family = material_family(store().get(req.query.signum)) if req.query.signum else None
    result = attribute(reference, q, min_per_group=req.min_per_carver,
                       residualize_material=req.residualize_material, query_family=query_family)
    return {
        **result,
        "reference_size": len(reference),
        "skipped_unlabelled": skipped,
        "labels_from": "Rundata (endast säkra signerade/attribuerade inskrifter med en ristare)",
        "metrics": METRICS,
    }
