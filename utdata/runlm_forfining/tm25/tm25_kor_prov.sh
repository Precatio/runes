#!/bin/zsh
# textmodel-25 (analysplaner/2026-11-28-formelmodellen-tm25.md, sha eb6d6962): provet på veck 1–4 med inställningen som
# valdes på veck 0 (val_val.json, som måste vara committad först), två körningar åt gången. Sist tm25_jamfor.py --prov.
cd "$(dirname "$0")/../../.."
export PYTHONPATH=.
F=utdata/runlm_forfining/tm25; L=/Volumes/2TB/Antigrvity/Runes/logs
mkdir -p $L
[ -s $F/val_val.json ] || { echo "val_val.json saknas – kör tm25_kor_val.sh först"; exit 1; }
git ls-files --error-unmatch $F/val_val.json > /dev/null 2>&1 && git diff --quiet HEAD -- $F/val_val.json ||
  { echo "val_val.json är inte committad (planen: valet committas innan veck 1–4 körs) – stopp"; exit 1; }
SET=($(.venv/bin/python -c "
import json, sys
v = json.load(open('$F/val_val.json'))['vald']
if not v:
    sys.exit(1)
print(v['formel'], v['l2'])")) || { echo "ingen inställning vald på veck 0 (negativt) – stopp"; exit 1; }
echo "$(date '+%F %T') start: inslag ${SET[1]}, L2 ${SET[2]}"
APP=(--contexts --lam_class 0.2 --tolerance 0.02 --window -1 --char_fills 15 --context_cands --n_cands 100 --by_word
     --near 0.1 --near_km 10 --own_d --name_cands 40)
run() {  # $1 = veck
  local n=prov_f$1
  .venv/bin/python -m scripts.runlm_restore_test --folds $1 $APP --formel ${SET[1]} --formel_l2 ${SET[2]} \
    --formel_cache $F/indata_f$1.json --out $F/$n.json > $L/tm25_$n.log 2>&1
  [ -s $F/$n.json ] && echo "$(date '+%F %T') klart $n" || echo "$(date '+%F %T') $n SAKNAS – se $L/tm25_$n.log"
}
run 1 & run 2 & wait
run 3 & run 4 & wait
.venv/bin/python $F/tm25_jamfor.py --prov
echo "$(date '+%F %T') klart"
