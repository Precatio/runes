"""Omskattningen av listkalibreringen (gap_list) med formelmodellen påslagen (textmodel-25, plan
analysplaner/2026-11-28-formelmodellen-tm25.md, sha eb6d6962: "Kalibreringen av svaren ses över innan dess"). Samma tåg
som textmodel-19 (utdata/runlm_forfining/tm19_pipeline.py), med formelmodellen (båda inslagen, L2 1, val_val.json) i
varje slag av luckor som kalibreringen skattas på. Allt skrivs under tm25/kalib/ och kalibreringen till
tm25/runlm_calibration_tm25.json; den levande data/runlm_calibration.json rörs inte.
  1 dokalts  dokumenterade luckor (runlm_documented_test --own_d --formel, den levande kalibreringen, som tm19:s dokalts),
             delarna 0–4; dok_alts_f* får den omrangordnade fördelningens fem första ord som alts
  2 klass3   utgivarnas luckor (runlm_gaps med tm19:s KLASS3_FLAGS och --formel); klass3_alla med formelmodellens ord,
             sannolikhet, alts och överensstämmelse
  3 mask     maskerade luckor: val_both_1_f0 och prov_f1–4 (appens inställning med formelmodellen), words = de sex
             första orden i den omrangordnade fördelningen (tm19 använde mask4 = tol02, den enklare inställningen utan
             formelmodellen; formelmodellen finns bara i appens inställning); det svåra maskeringsprovet (svart4) ingår
             inte i skattningen och kopieras från tm19 (utan formelmodellen) bara för rapportens rad
  4 fit      scripts.runlm_list_calibrate --write mot tm25/runlm_calibration_tm25.json (kopia av den levande), och samma
             skattning för kontroll utan formelmodellen men med appens inställning i maskeringen (kalib_kontroll/)
  5 dok5     dokumenterade luckor med formelmodellen och den nya kalibreringen + sammanfattning
  6 rapport  tm25_kalibrering.py med den nya kalibreringen
Tre körningar åt gången. Loggar: /Volumes/2TB/Antigrvity/Runes/logs/tm25_kal_*.log.
    PYTHONPATH=. .venv/bin/python utdata/runlm_forfining/tm25/tm25_kalib_pipeline.py [--stage N]"""
import argparse
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
F = os.path.dirname(HERE)
ROOT = os.path.abspath(os.path.join(F, "..", ".."))
K = os.path.join(HERE, "kalib")
KK = os.path.join(HERE, "kalib_kontroll")
LOGS = "/Volumes/2TB/Antigrvity/Runes/logs"
PY = os.path.join(ROOT, ".venv", "bin", "python")
LIVE = os.path.join(ROOT, "data", "runlm_calibration.json")
CAL19 = os.path.join(F, "tm19", "runlm_calibration_tm19.json")
CAL25 = os.path.join(HERE, "runlm_calibration_tm25.json")
CAL25K = os.path.join(KK, "runlm_calibration_kontroll.json")
SET = json.load(open(os.path.join(HERE, "val_val.json")))["vald"]
FORMEL = ["--formel", SET["formel"], "--formel_l2", SET["l2"]]
# tm19_pipeline.KLASS3_FLAGS (CANDS 40, TOL 0.02)
KLASS3_FLAGS = ["--max_gaps", "2000", "--lam_name", "0.05", "--lam_class", "0.2", "--window", "-1",
                "--char_fills", "15", "--context_cands", "--n_cands", "100", "--by_word",
                "--near", "0.1", "--near_km", "10.0", "--own_d", "--name_cands", "40", "--tolerance", "0.02"]
sys.path.insert(0, ROOT)


def run_parallel(cmds, tag, env=None, width=3):
    os.makedirs(LOGS, exist_ok=True)
    for start in range(0, len(cmds), width):
        procs = []
        for i, cmd in enumerate(cmds[start:start + width], start):
            log = open(os.path.join(LOGS, f"tm25_kal_{tag}_{i}.log"), "w")
            procs.append((subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                           env={**os.environ, "PYTHONPATH": ROOT, **(env or {})}), cmd))
        bad = [" ".join(cmd) for p, cmd in procs if p.wait() != 0]
        if bad:
            raise SystemExit(f"{tag}: misslyckades:\n" + "\n".join(bad))
    print(f"{tag}: klart ({len(cmds)} körningar)", flush=True)


def stage1():
    assert open(LIVE, "rb").read() == open(CAL19, "rb").read(), "den levande kalibreringen är inte tm19:s"
    run_parallel([[PY, "-m", "scripts.runlm_documented_test", "--fold", str(k), "--own_d", *FORMEL,
                   "--formel_cache", os.path.join(HERE, f"dok5_sim_f{k}.json"), "--out", os.path.join(K, f"dok_formel_f{k}.json")]
                  for k in range(5)], "dokalts")
    for k in range(5):
        d = json.load(open(os.path.join(K, f"dok_formel_f{k}.json")))
        old = json.load(open(os.path.join(HERE, f"dok5_formel_f{k}.json")))["rows"]
        # the same run as dok5_formel (the live calibration): every field it had must be the same
        assert [{x: y[x] for x in o} for o, y in zip(old, d["rows"], strict=True)] == old, f"del {k} avviker från dok5_formel_f{k}"
        rows = [dict(x, alts=x["alts_formel"], alts_ok=x["alts_ok_formel"]) for x in d["rows"]]
        json.dump({"fold": k, "rows": rows, "kalla": f"dok_formel_f{k}.json (alts = alts_formel)"},
                  open(os.path.join(K, f"dok_alts_f{k}.json"), "w"), ensure_ascii=False, indent=1)
    print("dok_alts: klart (alts = formelmodellens)", flush=True)


def stage2():
    run_parallel([[PY, "-m", "scripts.runlm_gaps", "--fold", str(k), *KLASS3_FLAGS, *FORMEL,
                   "--formel_cache", os.path.join(K, f"klass3_sim_f{k}.json"), "--out", os.path.join(K, f"klass3_formel_f{k}.json")]
                  for k in range(5)], "klass3")
    rows, settings, same = [], None, 0
    for k in range(5):
        d = json.load(open(os.path.join(K, f"klass3_formel_f{k}.json")))
        old = json.load(open(os.path.join(F, "tm19", f"klass3_f{k}.json")))["rows"]
        same += sum({x: y[x] for x in o} == o for o, y in zip(old, d["rows"], strict=False)) if len(old) == len(d["rows"]) else 0
        settings = settings or {**d["settings"], "fold": None}
        for x in d["rows"]:
            rows.append(dict(x, word=x["word_formel"], p=x["p_formel"], alts=x["alts_formel"], agrees=x["agrees_formel"],
                             word_app=x["word"], p_app=x["p"], alts_app=x["alts"], agrees_app=x["agrees"]))
    n_old = sum(len(json.load(open(os.path.join(F, "tm19", f"klass3_f{k}.json")))["rows"]) for k in range(5))
    print(f"klass3: appens fält som i tm19/klass3 i {same} av {n_old} rader", flush=True)
    json.dump({"settings": settings, "rows": rows, "app_som_tm19": [same, n_old]}, open(os.path.join(K, "klass3_alla.json"), "w"),
              ensure_ascii=False, indent=1)


def stage3():
    for k in range(5):
        src = os.path.join(HERE, "val_both_1_f0.json" if k == 0 else f"prov_f{k}.json")
        d = json.load(open(src))
        rows = []
        for x in d["rows"]:
            w10 = x.get("words10") or []
            s = sum(p for _, p, *_ in w10)
            re_ = sorted(((w, q * s, bool(o)) for (w, _, o, *_), (_, q) in zip(w10, x.get("formel_probs") or [], strict=False)),
                         key=lambda t: -t[1])
            rows.append({"sig": x["sig"], "kind": x["kind"], "n": x["n"], "words": [[w, round(p, 6), o] for w, p, o in re_[:6]],
                         "words_app": x["words"]})
        json.dump({"kalla": os.path.basename(src), "rows": rows}, open(os.path.join(K, f"mask4_f{k}.json"), "w"), ensure_ascii=False)
        # the check without the formula model: the app's setting in the masking test, the app's own words
        a = json.load(open(os.path.join(F, f"app_f{k}.json")))
        json.dump({"kalla": f"app_f{k}.json", "rows": [{"sig": x["sig"], "kind": x["kind"], "n": x["n"], "words": x["words"]}
                                                      for x in a["rows"]]},
                  open(os.path.join(KK, f"mask4_f{k}.json"), "w"), ensure_ascii=False)
    for name in ["klass3_alla.json"] + [f"dok_alts_f{k}.json" for k in range(5)]:
        shutil.copy2(os.path.join(F, "tm19", name), os.path.join(KK, name))
    # the hard masking test (svart4) is not in the fit, only in runlm_list_calibrate's report (which stops without it):
    # tm19's, without the formula model, in both directories
    for k in range(5):
        for d in (K, KK):
            shutil.copy2(os.path.join(F, "tm19", f"svart4_f{k}.json"), os.path.join(d, f"svart4_f{k}.json"))
    print("mask: klart (kalib/ och kalib_kontroll/)", flush=True)


def stage4():
    for d, cal, tag in ((K, CAL25, "fit"), (KK, CAL25K, "fit_kontroll")):
        shutil.copy2(LIVE, cal)
        r = subprocess.run([PY, "-m", "scripts.runlm_list_calibrate", "--write"], cwd=ROOT, capture_output=True, text=True,
                           env={**os.environ, "PYTHONPATH": ROOT, "RUNLM_FORFINING_DIR": d, "RUNLM_CALIBRATION": cal})
        open(os.path.join(LOGS, f"tm25_kal_{tag}.log"), "w").write(r.stdout + r.stderr)
        open(os.path.join(d, "fit_rapport.txt"), "w").write(r.stdout)
        if r.returncode != 0:
            raise SystemExit(f"{tag} misslyckades, se tm25_kal_{tag}.log")
        assert json.load(open(LIVE)) != json.load(open(cal)), f"{tag}: kalibreringen skrevs inte"
    assert open(LIVE, "rb").read() == open(CAL19, "rb").read(), "den levande kalibreringen ändrades"
    print("fit: klart (tm25/runlm_calibration_tm25.json; den levande filen orörd)", flush=True)


def stage5():
    run_parallel([[PY, "-m", "scripts.runlm_documented_test", "--fold", str(k), "--own_d", *FORMEL,
                   "--formel_cache", os.path.join(HERE, f"dok5_sim_f{k}.json"), "--out", os.path.join(HERE, f"dok5_kal25_f{k}.json")]
                  for k in range(5)], "dok5", env={"RUNLM_CALIBRATION": CAL25})
    r = subprocess.run([PY, "-m", "scripts.runlm_documented_test", "--summary_formel", os.path.join(HERE, "dok5_kal25")], cwd=ROOT,
                       capture_output=True, text=True, env={**os.environ, "PYTHONPATH": ROOT, "RUNLM_CALIBRATION": CAL25})
    print(r.stdout[-1500:], r.stderr[-1500:], flush=True)


def stage6():
    r = subprocess.run([PY, os.path.join(HERE, "tm25_kalibrering.py"), "--dok", "dok5_kal25", "--ut", "tm25_kalibrering_kal25.json"],
                       cwd=ROOT, capture_output=True, text=True, env={**os.environ, "PYTHONPATH": ROOT, "RUNLM_CALIBRATION": CAL25})
    print(r.stdout, r.stderr[-1500:], flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", type=int, default=None)
    a = ap.parse_args()
    os.makedirs(K, exist_ok=True)
    os.makedirs(KK, exist_ok=True)
    stages = {1: stage1, 2: stage2, 3: stage3, 4: stage4, 5: stage5, 6: stage6}
    for n in ([a.stage] if a.stage else [1, 2, 3, 4, 5, 6]):
        print(f"--- etapp {n}", flush=True)
        stages[n]()
    print("TÅGET KLART", flush=True)


if __name__ == "__main__":
    main()
