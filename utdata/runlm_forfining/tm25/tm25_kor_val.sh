#!/bin/zsh
# textmodel-25 (analysplaner/2026-11-28-formelmodellen-tm25.md, sha eb6d6962): valet på veck 0. Formelmodellen med appens
# flaggor (som tm23), rutnätet inslag ∈ {pos, agree, both} × L2 ∈ {0,1, 1, 10}, nio inställningar.
# Den första körningen (both, 1) är den tunga: appen på veck 0 och de simulerade luckorna i träningsstenarna. Den skriver
# luckornas indata (indata_f0.json); de åtta andra läser dem och gör bara omrangordningen (minuter), två åt gången.
# Sist tm25_jamfor.py --val, som väljer mot app_f0 och skriver val_val.json (committas före veck 1–4).
cd "$(dirname "$0")/../../.."
export PYTHONPATH=.
F=utdata/runlm_forfining/tm25; L=/Volumes/2TB/Antigrvity/Runes/logs
mkdir -p $L
APP=(--contexts --lam_class 0.2 --tolerance 0.02 --window -1 --char_fills 15 --context_cands --n_cands 100 --by_word
     --near 0.1 --near_km 10 --own_d --name_cands 40)
C=$F/indata_f0.json
run() {  # $1 = inslag, $2 = L2
  local n=val_$1_$2_f0
  if [ -s $F/$n.json ]; then echo "$(date '+%F %T') $n finns redan"; return; fi
  .venv/bin/python -m scripts.runlm_restore_test --folds 0 $APP --formel $1 --formel_l2 $2 --formel_cache $C \
    --out $F/$n.json > $L/tm25_$n.log 2>&1
  [ -s $F/$n.json ] && echo "$(date '+%F %T') klart $n" || echo "$(date '+%F %T') $n SAKNAS – se $L/tm25_$n.log"
}
echo "$(date '+%F %T') start"
run both 1
[ -s $C ] || { echo "$C saknas – stopp"; exit 1; }
i=0
for feat in pos agree both; do
  for l2 in 0.1 1 10; do
    [[ $feat == both && $l2 == 1 ]] && continue
    run $feat $l2 &
    i=$((i + 1))
    (( i % 2 == 0 )) && wait
  done
done
wait
.venv/bin/python $F/tm25_jamfor.py --val
echo "$(date '+%F %T') klart"
