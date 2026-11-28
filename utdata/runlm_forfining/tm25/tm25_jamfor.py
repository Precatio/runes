"""Jämförelserna i analysplaner/2026-11-28-formelmodellen-tm25.md (sha eb6d6962): parvis per lucka mot appens inställning
(app_f0–4), bara runstenar. Appens val är fälten word/word_ok, formelmodellens word_formel/word_ok_formel (samma rad).
  --val:  rutnätet på veck 0 (val_<inslag>_<L2>_f0.json) mot app_f0. Valet: flest vunna minus förlorade nåbara luckor
          (det rätta ordet bland appens tio bästa förslag), utan nya säkra fel (svar ≥ 95 % som är fel här men inte i
          app_f0). Lika → färre inslag (pos eller agree före both), sedan starkare regularisering (större L2), sist
          planens ordning (platsmodellen före kongruensen). Ger ingen kombination fler vunna än förlorade stoppas arbetet.
          Skriver val_val.json, som committas innan veck 1–4 körs.
  --prov: prov_f1–4 (den valda inställningen) mot app_f1–4 och planens fyra villkor; skriver tm25_sammanfattning.json.
Säkra svar: tm.calibrate_gap (tm19:s kalibrering) på ordets sannolikhet. För formelmodellen är den p_word_formel: den
omrangordnade sannolikheten över de tio förslagen gånger de tios andel hos appen (massan utanför dem räknas alltså
fortfarande som osäkerhet; med vikterna β₀ blir den appens egen). Den enbart omnormerade (p_word_formel_renorm)
redovisas beskrivande. Bedömningen med runlm.same_word (samma ord i en annan normalisering räknas som rätt) är
beskrivande, för båda modellerna, liksom räkningen per typ (verbens numerus, prepositioner, namn, övrigt).
Appens fält i formelkörningen måste vara desamma som i app_f*: annars är jämförelsen inte parvis mot appen, och
skriptet stannar.
    PYTHONPATH=. .venv/bin/python utdata/runlm_forfining/tm25/tm25_jamfor.py --val|--prov"""
import argparse
import json
import os
import sys

sys.path.insert(0, ".")
from src import runlm as rl  # noqa: E402
from src import textmodel as tm  # noqa: E402

F = "utdata/runlm_forfining/"
T = F + "tm25/"
PLAN = "analysplaner/2026-11-28-formelmodellen-tm25.md (sha eb6d6962)"
GRID = [(f, l2) for f in ("pos", "agree", "both") for l2 in ("0.1", "1", "10")]
N_FEAT = {"pos": 1, "agree": 1, "both": 2}
TYPES = ("verbens numerus", "preposition", "namn", "övrigt")
_d = None


def records():
    global _d
    if _d is None:
        _d = tm._records()
    return _d


def load(path):
    by = records()["by"]
    return [x for x in json.load(open(path))["rows"] if rl.object_kind(by[x["sig"]]) == "runsten"]


def sure(p, word, x):
    G = records()["G"]
    return bool(word and word != "<unk>" and tm.calibrate_gap(p, word, x["n"], G, x["kind"] == "helt ord") >= 0.95)


def compare(A, B):
    """A: app_f* (appens val), B: formelkörningen (samma luckor i samma ordning)."""
    assert len(A) == len(B), (len(A), len(B))
    pair = lambda: {"n": 0, "won": 0, "lost": 0, "ok_base": 0, "ok_new": 0}  # noqa: E731
    r = {"nabara": pair(), "alla": pair(), "same_word": pair(),
         "short": {"new_right": 0, "new_errors": 0},
         "sure": {"base": [0, 0], "new": [0, 0], "new_sure_errors": 0},
         "sure_renorm": {"new": [0, 0], "new_sure_errors": 0},
         "changed": 0,
         # fel val bland förslagen: nåbar lucka där appen valde fel; rättade och nya fel per typ
         "per_typ": {t: {"fel_val_bland_forslagen": 0, "rattade": 0, "nabara_ratt_i_app": 0, "nya_fel": 0} for t in TYPES}}
    mismatch = 0
    for x, y in zip(A, B):
        assert (x["sig"], x["kind"], x["truth"]) == (y["sig"], y["kind"], y["truth"])
        mismatch += (x["word"], x["word_ok"], x["top"]) != (y["word"], y["word_ok"], y["top"])
        b, n = bool(x["word_ok"]), bool(y["word_ok_formel"])
        won, lost = n and not b, b and not n
        groups = ["alla"] + (["nabara"] if y["reachable"] else [])
        for g in groups:
            a = r[g]
            a["n"] += 1; a["won"] += won; a["lost"] += lost; a["ok_base"] += b; a["ok_new"] += n
        sb, sn = bool(y["word_ok_sw"]), bool(y["word_ok_formel_sw"])
        s = r["same_word"]
        s["n"] += 1; s["won"] += sn and not sb; s["lost"] += sb and not sn; s["ok_base"] += sb; s["ok_new"] += sn
        r["changed"] += bool(y["formel_changed"])
        if x["n"] <= 2:
            r["short"]["new_right"] += won
            r["short"]["new_errors"] += (b or not x["word"]) and bool(y["word_formel"] and y["word_formel"] != "<unk>" and not n)
        sx = sure(x["p_word"], x["word"], x)
        sy = sure(y["p_word_formel"], y["word_formel"], y)
        sr = sure(y["p_word_formel_renorm"], y["word_formel"], y)
        r["sure"]["base"][0] += sx; r["sure"]["base"][1] += sx and not b
        r["sure"]["new"][0] += sy; r["sure"]["new"][1] += sy and not n
        r["sure"]["new_sure_errors"] += (sy and not n) and not (sx and not b)
        r["sure_renorm"]["new"][0] += sr; r["sure_renorm"]["new"][1] += sr and not n
        r["sure_renorm"]["new_sure_errors"] += (sr and not n) and not (sx and not b)
        if y["reachable"]:
            t = r["per_typ"][y["gap_type"]]
            if not b:
                t["fel_val_bland_forslagen"] += 1; t["rattade"] += n
            else:
                t["nabara_ratt_i_app"] += 1; t["nya_fel"] += not n
    r["app_avviker"] = mismatch
    return r


def add(a, b):
    out = {}
    for k, v in a.items():
        out[k] = add(v, b[k]) if isinstance(v, dict) else ([p + q for p, q in zip(v, b[k])] if isinstance(v, list) else v + b[k])
    return out


def check_app(r, name):
    if r["app_avviker"]:
        sys.exit(f"{name}: appens val avviker från app_f* i {r['app_avviker']} luckor – jämförelsen är inte parvis mot appen; stopp")


def line(r):
    return (f"nåbara {r['nabara']['n']}: vunna {r['nabara']['won']} förlorade {r['nabara']['lost']}; alla {r['alla']['n']}: "
            f"vunna {r['alla']['won']} förlorade {r['alla']['lost']}; ≥ 95 % (svar, fel) {r['sure']['base']} → {r['sure']['new']}, "
            f"nya säkra fel {r['sure']['new_sure_errors']}; korta: nya rätt {r['short']['new_right']}, nya fel {r['short']['new_errors']}; "
            f"same_word rätt {r['same_word']['ok_base']} → {r['same_word']['ok_new']}")


ap = argparse.ArgumentParser()
ap.add_argument("--val", action="store_true")
ap.add_argument("--prov", action="store_true")
args = ap.parse_args()

if args.val:
    missing = [f"val_{f}_{l2}_f0.json" for f, l2 in GRID if not os.path.exists(T + f"val_{f}_{l2}_f0.json")]
    if missing:
        sys.exit(f"saknas: {', '.join(missing)} – kör klart tm25_kor_val.sh")
    base = load(F + "app_f0.json")
    tab = []
    for f, l2 in GRID:
        path = T + f"val_{f}_{l2}_f0.json"
        r = compare(base, load(path))
        check_app(r, path)
        meta = json.load(open(path)).get("formel", {})
        tab.append({"formel": f, "l2": l2, "fil": os.path.basename(path), "vikter": meta.get("per_veck"),
                    "netto": r["nabara"]["won"] - r["nabara"]["lost"], "godkand": r["sure"]["new_sure_errors"] == 0, **r})
        print(f"{f:>5} L2 {l2:>3}: {line(r)}")
    ok = sorted((x for x in tab if x["godkand"]),
                key=lambda x: (-x["netto"], N_FEAT[x["formel"]], -float(x["l2"]), ("pos", "agree", "both").index(x["formel"])))
    best = ok[0] if ok and ok[0]["netto"] > 0 else None
    out = {"plan": PLAN, "jamfort_med": "app_f0.json",
           "regel": "flest vunna minus förlorade nåbara luckor utan nya säkra fel (≥ 95 %); lika → färre inslag, sedan större L2, "
                    "sist platsmodellen före kongruensen",
           "vald": ({"formel": best["formel"], "l2": best["l2"]} if best else None), "stopp": best is None, "tabell": tab}
    json.dump(out, open(T + "val_val.json", "w"), ensure_ascii=False, indent=1)
    if best is None:
        print("INGEN kombination ger fler vunna än förlorade nåbara luckor (utan nya säkra fel) på veck 0 – arbetet stoppas, "
              "redovisas som negativt (val_val.json).")
        sys.exit(1)
    print(f"VALD: inslag {best['formel']}, L2 {best['l2']} (netto {best['netto']}). "
          f"Committa {T}val_val.json (git add -f) innan tm25_kor_prov.sh körs.")

if args.prov:
    V = json.load(open(T + "val_val.json"))
    if not V.get("vald"):
        sys.exit("ingen inställning vald på veck 0 – inget prov")
    per = {}
    for k in range(1, 5):
        meta = json.load(open(T + f"prov_f{k}.json")).get("formel", {})
        if (meta.get("features"), float(meta.get("l2", "nan"))) != (V["vald"]["formel"], float(V["vald"]["l2"])):
            sys.exit(f"prov_f{k}.json kördes inte med den valda inställningen {V['vald']} – stopp")
        per[k] = compare(load(F + f"app_f{k}.json"), load(T + f"prov_f{k}.json"))
        check_app(per[k], f"prov_f{k}.json")
    tot = per[1]
    for k in range(2, 5):
        tot = add(tot, per[k])
    c1 = tot["nabara"]["won"] > tot["nabara"]["lost"]
    c2 = tot["alla"]["won"] - tot["alla"]["lost"] >= 0
    c3 = tot["sure"]["new"][1] <= tot["sure"]["base"][1]
    c4 = tot["short"]["new_errors"] <= tot["short"]["new_right"]
    S = {"plan": PLAN, "vald": V["vald"], "per_veck": per, "totalt": tot,
         "villkor": {"1_nabara": c1, "2_alla": c2, "3_saker": c3, "4_korta": c4}, "haller": c1 and c2 and c3 and c4,
         "nasta_steg": "håller det: dokumenterade luckor (dok5: ≥ 252 rätt av 361, ≤ 2 fel bland svar ≥ 95 %) och översyn "
                       "av kalibreringen innan formelmodellen slås på i appen",
         "vikter_per_veck": {k: json.load(open(T + f"prov_f{k}.json")).get("formel", {}).get("per_veck") for k in range(1, 5)}}
    json.dump(S, open(T + "tm25_sammanfattning.json", "w"), ensure_ascii=False, indent=1)
    print(line(tot))
    print("per typ (fel val bland förslagen → rättade; rätt i app → nya fel):",
          {t: f"{v['rattade']}/{v['fel_val_bland_forslagen']}, nya fel {v['nya_fel']}/{v['nabara_ratt_i_app']}"
           for t, v in tot["per_typ"].items()})
    print(f"HÅLLER: {S['haller']} {S['villkor']}")
