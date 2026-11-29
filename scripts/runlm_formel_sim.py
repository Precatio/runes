"""De simulerade luckorna för formelmodellens vikter (textmodel-25, analysplaner/2026-11-28-formelmodellen-tm25.md, sha
eb6d6962), för prov som inte är maskeringsprovet: de dokumenterade luckorna (scripts/runlm_documented_test.py --formel)
och utgivarnas luckor (scripts/runlm_gaps.py --formel). Luckorna görs som i scripts/runlm_restore_test.py --formel:
sim_groups ur provets träningsstenar, en modell per grupp utan gruppens stenar (make_model), dragningen (draw) och
fyllningen (fill_gap) med provets egna inställningar (flags, maskeringsprovets flaggor). Provstenarna (test_sigs) finns
aldrig bland grupperna eller i någon modell här (läckspärr)."""
from __future__ import annotations

import json
import os
import random
import sys

from src import runlm_formel as formel

SIM_FIELDS = ("sig", "kind", "n", "gold_word", "is_name", "word", "word_ok", "p_word", "words10", "ctx", "gap_ix")


def simulate(test_sigs: set, flags: list, seed_k: int, n_groups: int, per: int, cache: str | None, signature: dict, label: str):
    """(träningens texter, grupperna, de simulerade raderna). test_sigs: provstenarna, som hålls utanför allt;
    seed_k: talet i fröna (2500 + k för grupperna, 2600/2700 + 10k + grupp för dragningen, som i maskeringsprovet).
    cache: fil där luckorna sparas och läses (signature måste stämma)."""
    import scripts.runlm_restore_test as RT
    RT.args = RT.ap.parse_args(flags)
    train_recs = [r for r in RT.V if r["signum"] not in test_sigs]
    if cache and os.path.exists(cache):
        c = json.load(open(cache))
        if c["signature"] != signature:
            sys.exit(f"{cache} gjordes med andra inställningar: {c['signature']} – ta bort filen")
        print(f"{label}: simulerade luckor ur {cache}", flush=True)
        return train_recs, c["groups"], c["sim"]
    train_c = [(r, g) for r, g in RT.cands if r["signum"] not in test_sigs]
    groups = formel.sim_groups([r["signum"] for r, _ in train_c], n_groups, per, seed=2500 + seed_k)
    by_sig = {r["signum"]: (r, g) for r, g in train_c}
    sim = []
    for gi, sigs in enumerate(groups):
        held = set(sigs)
        assert not held & test_sigs, "en provsten bland de simulerade luckorna"
        mi = RT.make_model([r for r in train_recs if r["signum"] not in held], test_sigs | held)
        infl_i = RT.infl_sets(mi)
        srng, strng = random.Random(2600 + 10 * seed_k + gi), random.Random(2700 + 10 * seed_k + gi)
        for i_, sg in enumerate(sigs, 1):
            r, (groups_, gw) = by_sig[sg]
            if i_ == 1 or i_ % 10 == 0:
                print(f"{label}: simulerade luckor, grupp {gi + 1} av {len(groups)}, sten {i_} av {len(sigs)}", flush=True)
            for gap in RT.draw(groups_, gw, srng, strng):
                row = RT.fill_gap(mi, r, groups_, *gap, infl_i, formel_inputs=True)
                if row is not None:
                    sim.append({x: row[x] for x in SIM_FIELDS} | {"grp": gi})
        del mi
    if cache:
        json.dump({"signature": signature, "groups": groups, "sim": sim}, open(cache, "w"), ensure_ascii=False)
    return train_recs, groups, sim
