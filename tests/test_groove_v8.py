"""Regression and adversarial tests for groove-8 improvements:
- local surface leveling & rim-chord depth on tilted stone faces,
- cross-section shape metrics (fullness, width ratio, signed asymmetry) & spall step detection,
- in-band zigzag crack & band-crossing fissure rejection and elimination of orphan rune slices,
- wide-band direction field stability (no interior singularity),
- hand_profile(), leak-free material residualization, and rune-level P6 synthesis.stone_tests().
"""
import numpy as np
import pytest

from src import rune_bands
from src.auto_grooves import analyze_grooves
from src.slice_analysis import calculate_v_angle
from src.stats import METRICS, attribute, hand_profile
from src.synthesis import stone_tests
from src.synthetic import rune_stone


def _tilted_v_profile(tilt_deg: float, angle_deg: float = 90.0, depth_mm: float = 2.5,
                      half_window: float = 12.0, step: float = 0.2):
    """Symmetric V-groove carved into a stone face tilted by tilt_deg."""
    xs = np.arange(-half_window, half_window + 1e-9, step)
    k = 1.0 / np.tan(np.radians(angle_deg / 2.0))
    z_flat = np.minimum(0.0, k * np.abs(xs) - depth_mm)
    rad = np.radians(tilt_deg)
    xr = xs * np.cos(rad) - z_flat * np.sin(rad)
    zr = xs * np.sin(rad) + z_flat * np.cos(rad)
    order = np.argsort(xr)
    return xr[order], zr[order]


@pytest.mark.parametrize("tilt_deg", [0.0, 9.0, 15.0, -12.0])
def test_tilted_surface_recovers_true_angle_depth_and_symmetry(tilt_deg):
    x, z = _tilted_v_profile(tilt_deg, angle_deg=90.0, depth_mm=2.5)
    m = calculate_v_angle(x, z)
    assert m["valid_walls"] is True
    assert m["apex_vinkel_deg"] == pytest.approx(90.0, abs=2.0)
    assert m["spårdjup_mm"] == pytest.approx(2.5, abs=0.15)
    assert m["asymmetri_deg"] < 2.0
    assert m["surface_tilt_deg"] == pytest.approx(tilt_deg, abs=1.5)
    assert m["left_shoulder"] > 0 and m["right_shoulder"] < len(m["x"]) - 1


def test_fullness_and_width_ratio_separate_v_from_u_grooves():
    xs = np.arange(-12.0, 12.0 + 1e-9, 0.1)
    # Sharp 90° V-groove, 3 mm deep
    z_v = np.minimum(0.0, np.abs(xs) - 3.0)
    # U-groove (flat-bottomed / rounded-wall chisel profile, 3 mm deep, ~6 mm wide)
    z_u = np.where(np.abs(xs) <= 2.2, -3.0, np.minimum(0.0, 3.0 * (np.abs(xs) - 2.2) - 3.0))
    mv = calculate_v_angle(xs, z_v)
    mu = calculate_v_angle(xs, z_u)
    assert mv["fyllnadsgrad"] == pytest.approx(0.50, abs=0.06)
    assert mu["fyllnadsgrad"] > 0.72
    assert mv["breddkvot_75_25"] < 0.40
    assert mu["breddkvot_75_25"] > 0.75


def test_signed_asymmetry_preserves_chisel_handedness():
    xs = np.arange(-12.0, 12.0 + 1e-9, 0.1)
    # Left wall steeper (-1.8), right wall shallower (+0.9) vs mirrored
    z_a = np.minimum(0.0, np.where(xs < 0, -1.8 * xs - 3.0, 0.9 * xs - 3.0))
    z_b = np.minimum(0.0, np.where(xs < 0, -0.9 * xs - 3.0, 1.8 * xs - 3.0))
    ma, mb = calculate_v_angle(xs, z_a), calculate_v_angle(xs, z_b)
    assert ma["asymmetri_riktad_deg"] > 10.0
    assert mb["asymmetri_riktad_deg"] < -10.0
    assert ma["asymmetri_riktad_deg"] == pytest.approx(-mb["asymmetri_riktad_deg"], abs=1.0)


def test_spall_step_is_flagged_by_rim_step_ratio():
    xs = np.arange(-12.0, 12.0 + 1e-9, 0.1)
    # Left stone surface at z = 0, spalled/lowered right surface at z = -2.2, groove dipping to -3.0
    z = np.where(xs < -2.0, 0.0,
        np.where(xs < 0.0, -1.5 * (xs + 2.0),
        np.where(xs < 1.0, -3.0 + 0.8 * xs, -2.2)))
    m = calculate_v_angle(xs, z)
    assert m["rim_step_ratio"] > 0.75


def test_wide_band_field_has_no_interior_singularity():
    # A 180 mm wide horizontal band (much wider than 12 * SMOOTH_MM = 144 mm)
    res = 1.0
    H, W = 260, 400
    mask = np.zeros((H, W), bool)
    mask[40:220, 20:380] = True
    f = rune_bands.band_field(mask, res)
    # Dead center (row 130, col 200) must still run horizontally: |tx| > 0.9, |ty| < 0.2
    assert abs(float(f["tx"][130, 200])) > 0.9
    assert abs(float(f["ty"][130, 200])) < 0.2


def test_in_band_cracks_and_crossing_fissures_are_rejected(monkeypatch):
    # Band runs horizontally between y = -45 and +45 mm; add 5 valid runes, an in-band zigzag crack,
    # and a continuous fissure cutting straight from outside (y = -110) through the band (y = +30).
    segs = [((-190, 45), (190, 45)), ((-190, -45), (190, -45))]
    for x in (-150, -95, -40, 15, 70):
        segs.append(((x, -42), (x, 42)))
        segs.append(((x, 10), (x + 20, 35)))
    # In-band zigzag crack around x = 115..175
    rng = np.random.default_rng(7)
    p = np.array([110.0, -32.0])
    for i in range(10):
        q = p + np.array([6.0 if i % 2 == 0 else -5.5, 6.5])
        segs.append((tuple(p), tuple(q)))
        p = q
    # Long fissure crossing from deep outside (y=-110) across the band edge into y=+25
    segs.append(((155.0, -110.0), (165.0, 25.0)))

    mesh = rune_stone(size=(440, 260), resolution=0.6, segments=segs, depth_mm=3.0, opening_angle_deg=80)

    def fake_bands(depth, region, res, hf, sha256):
        H, W = depth.shape
        wy = (hf.a0 + np.arange(W) * res)[None, :] * hf.u[1] + (hf.b0 + np.arange(H) * res)[:, None] * hf.v[1]
        mask = (np.abs(wy) <= 42) & region
        f = rune_bands.band_field(mask, res)
        f.update({"source": "ritade", "empty": False, "coverage": float(mask[region].mean())})
        return f

    monkeypatch.setattr(rune_bands, "bands_for", fake_bands)
    r = analyze_grooves(mesh, [0, 0, 1])
    acc = [s for s in r["slices"] if s["accepted"]]
    assert acc
    # Zero orphan rune slices in band mode
    assert all(s.get("rune_id") is not None for s in acc)
    # Both crack mechanisms were caught (zigzag/uneven or band-crossing or non-rune-stroke)
    reasons = r["counts"]["rejection_reasons"]
    crack_rej = (reasons.get("naturlig spricka (ojämn bredd eller sicksack)", 0)
                 + reasons.get("spricka/linje som skär genom slingkanten", 0)
                 + reasons.get("inte runstreck längs slingan", 0))
    assert crack_rej > 0
    # Extended shape metrics and hand_profile are populated
    assert all("fyllnadsgrad" in s and "breddkvot_75_25" in s for s in acc)
    hp = r["hand_profile"]
    assert hp is not None and hp["fyllnadsgrad"]["mean"] == pytest.approx(0.50, abs=0.12)
    assert hp["unit"] == "runa"


def test_hand_profile_computes_stav_bistav_and_pecking_rhythm():
    slices = []
    for rid in range(1, 5):
        for k, d in enumerate([2.8, 3.2, 2.9, 3.1]):
            slices.append({
                "rune_id": rid, "stroke_id": rid * 10, "stroke_type": "stav",
                "spårdjup_mm": d, "apex_vinkel_deg": 80.0, "fyllnadsgrad": 0.52,
                "breddkvot_75_25": 0.34, "asymmetri_riktad_deg": 4.0,
            })
        for k, d in enumerate([1.8, 2.0, 1.9]):
            slices.append({
                "rune_id": rid, "stroke_id": rid * 10 + 1, "stroke_type": "bistav",
                "spårdjup_mm": d, "apex_vinkel_deg": 92.0, "fyllnadsgrad": 0.55,
                "breddkvot_75_25": 0.38, "asymmetri_riktad_deg": 2.0,
            })
    hp = hand_profile(slices)
    assert hp["unit"] == "runa"
    assert hp["stav_bistav_depth_ratio"] == pytest.approx(1.9 / 3.0, abs=0.02)
    assert hp["stav_bistav_angle_diff_deg"] == pytest.approx(12.0, abs=0.5)
    assert hp["pecking_cv"] is not None and hp["pecking_cv"] > 0
    assert hp["n_strokes_rhythm"] == 8


def test_material_residualization_removes_rock_confounding():
    rng = np.random.default_rng(42)
    # Realistic archaeological confounding: softer sandstone widens angle & lowers depth/width along the same
    # physical axes that separate carvers A and B; carver A mostly carves granite and carver B mostly sandstone.
    # Raw attribution mistakes a sandstone stone by A for carver B; leak-free material residualization removes
    # the rock-family shift and recovers carver A.
    rock_offset = {"granit": np.array([0.0, 0.0, 0.0, 0.0]), "sandsten": np.array([15.0, -1.0, 1.5, -0.12])}
    carver_mu = {"A": np.array([75.0, 3.0, 5.5, 0.52]), "B": np.array([80.0, 2.7, 6.0, 0.47])}
    sd = np.array([1.2, 0.12, 0.2, 0.02])
    ref = []
    for c, counts in (("A", {"granit": 6, "sandsten": 1}), ("B", {"granit": 1, "sandsten": 6})):
        for fam, cnt in counts.items():
            for k in range(cnt):
                v = carver_mu[c] + rock_offset[fam] + rng.normal(0, sd)
                ref.append({"group": c, "label": f"{c}_{fam}_{k}", "family": fam, "values": v.tolist()})
    q = (carver_mu["A"] + rock_offset["sandsten"]).tolist()
    raw = attribute(ref, q, residualize_material=False)
    res = attribute(ref, q, residualize_material=True, query_family="sandsten")
    assert raw["ranking"][0]["group"] == "B"  # confounded by sandstone!
    assert res["ranking"][0]["group"] == "A"  # residualized recovers true carver A!
    assert res["evaluation"]["top1_accuracy"] >= 0.85
    assert res["evaluation"]["top1_accuracy"] > raw["evaluation"]["top1_accuracy"]
    assert res["evaluation"]["residualized_material"] is True


def test_synthesis_stone_tests_uses_runes_and_stable_metrics():
    rng = np.random.default_rng(1)
    def make_stone(shift=0.0):
        out = []
        for r in range(12):
            base = {m: 80.0 + shift + rng.normal(0, 6) for m in METRICS}
            for _ in range(8):
                out.append({**{m: base[m] + rng.normal(0, 0.5) for m in METRICS}, "rune_id": r})
        return out
    q = make_stone(0.0)
    same = make_stone(0.0)
    diff = make_stone(20.0)
    res = stone_tests(q, [{"signum": "S1", "slices": same}, {"signum": "S2", "slices": diff}], n_perm=499)
    assert res["n"] == 2
    assert all(t["unit"] == "runa" for t in res["tests"])
    assert res["tests"][0]["n"] == 12
    assert res["tests"][0]["compatible"] is True
    assert res["tests"][1]["compatible"] is False
