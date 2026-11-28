#!/bin/zsh
# textmodel-25 (analysplaner/2026-11-28-formelmodellen-tm25.md, sha eb6d6962): de dokumenterade luckorna (dok5) med den
# inställning som valdes på veck 0 (val_val.json: båda inslagen, L2 1). Som textmodel-19:s dok5 (tm19_pipeline.py,
# etapp 5): appens modell för delen, panelens inställningar, ristarens egen ordgränsandel (--own_d) och den levande
# kalibreringen (= tm19/runlm_calibration_tm19.json). Först kontrollen att flaggan av ger samma rader som tm19/dok5_f2
# (bredvid del 0), sedan delarna två åt gången. Sist sammanfattningen mot planens krav (≥ 252 rätt, ≤ 2 säkra fel).
cd "$(dirname "$0")/../../.."
export PYTHONPATH=.
F=utdata/runlm_forfining/tm25; L=/Volumes/2TB/Antigrvity/Runes/logs
mkdir -p $L
cmp -s data/runlm_calibration.json utdata/runlm_forfining/tm19/runlm_calibration_tm19.json ||
  { echo "den levande kalibreringen är inte tm19:s – stopp"; exit 1; }
SET=($(.venv/bin/python -c "
import json
v = json.load(open('$F/val_val.json'))['vald']
print(v['formel'], v['l2'])"))
echo "$(date '+%F %T') start: inslag ${SET[1]}, L2 ${SET[2]}"
off() {  # $1 = del: utan formelmodellen, ska ge tm19/dok5_f$1
  .venv/bin/python -m scripts.runlm_documented_test --fold $1 --own_d --out $F/dok5_av_f$1.json > $L/tm25_dok5_av_f$1.log 2>&1
  echo "$(date '+%F %T') klart av del $1"
}
run() {  # $1 = del
  local n=dok5_formel_f$1
  .venv/bin/python -m scripts.runlm_documented_test --fold $1 --own_d --formel ${SET[1]} --formel_l2 ${SET[2]} \
    --formel_cache $F/dok5_sim_f$1.json --out $F/$n.json > $L/tm25_$n.log 2>&1
  [ -s $F/$n.json ] && echo "$(date '+%F %T') klart $n" || echo "$(date '+%F %T') $n SAKNAS – se $L/tm25_$n.log"
}
off 2 & run 0 & wait
run 1 & run 2 & wait
run 3 & run 4 & wait
.venv/bin/python -m scripts.runlm_documented_test --summary_formel $F/dok5_formel
echo "$(date '+%F %T') klart"
