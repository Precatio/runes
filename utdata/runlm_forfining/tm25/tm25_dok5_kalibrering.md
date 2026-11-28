# textmodel-25: dokumenterade luckor och kalibreringen (2026-11-29)

Plan `analysplaner/2026-11-28-formelmodellen-tm25.md` (sha eb6d6962). Det här är de två sista stegen före appen. Inställningen är
den som valdes på veck 0 (`val_val.json`): båda inslagen, L2 = 1. Ingenting i appen är ändrat, och `src/textmodel.py` är
orörd.

## 1. Dokumenterade luckor (dok5)

**Hur provet kördes.** `scripts/runlm_documented_test.py` har fått flaggan `--formel`, som är av som standard. Körningen
gjordes med `tm25_kor_dok5.sh`, på samma sätt som textmodel-19:s dok5:
- appens modell för delen och panelens inställningar;
- `--own_d` och den levande kalibreringen, som är densamma som `tm19/runlm_calibration_tm19.json`.

**Omrangordningen** är densamma som i maskeringsprovet (`src/runlm_formel.py`), och vikterna skattas på samma sätt:
- 4 × 40 träningsstenar får simulerade luckor;
- luckorna dras och fylls som i `runlm_restore_test.py`, med appens flaggor;
- varje grupp hålls utanför sin egen modell.

**Träningsstenarna** är de som appens modell för delen lärde sig av (`textmodel.fold_of` ≠ delen). Inget från delens egna
stenar används, och det kontrolleras i koden.

**Vad som skrivs ut.** Appens tio bästa ord får de omrangordnade sannolikheterna, gånger de tios andel. Sedan väljer appens
egen listkalibrering (`calibrate_words`) ordet och ger procenten, som i panelen.

**Kontroller:**
- Flaggan av ger exakt tm19:s rader: `dok5_av_f2.json` = `tm19/dok5_f2.json` (71 luckor).
- I formelkörningen är appens fält identiska med `tm19/dok5_f0–f4` i alla 424 luckor.
- Med vikterna β₀ = (1, 0, 0) ger omrangordningen appens val i alla luckor.

**Utfallet** (runstenar, 361 luckor; `dok5_formel_sammanfattning.json`):

| | rätt | svar ≥ 95 % | fel bland dem |
|---|---|---|---|
| appen (textmodel-19, tm19/dok5) | 252 | 158 | 2 |
| formelmodellen | **255** | 141 | **2** |
| kravet i planen | ≥ 252 | | ≤ 2 |

**Kravet håller: 255 rätt och 2 fel bland svaren ≥ 95 %.**

**Detaljerna:**
- **Ändrade val och utfall:** valet ändrades i 23 luckor, med 6 vunna och 3 förlorade.
  - Vunna: U 860 *guð*, U 1022 *runaR*, Sm 96 *æftiR* (två luckor), N 184 *guð* och U 247.
  - Förlorade: U 847 *sloða* (två luckor) och U 1156.
- **De säkra felen** är desamma som förut: U 657 *halfdan* och N 184 *sun* mot *son*.
- **Färre säkra svar:**
  - 20 svar sjönk under 95 %, och alla 20 var rätt;
  - 3 nya svar kom upp över 95 %.
  - Formelmodellen gör alltså svaren något mindre säkra. Medelprocenten sjönk från 71,8 till 70,9.
- **Valet direkt efter omrangordningen** (som i maskeringsprovet, utan listkalibreringen): 253 rätt, med 141 svar ≥ 95 %
  och 2 fel. Det klarar också kravet.
- **Jämförelse med den äldre generationen:** textmodel-18 (filerna `dok5_f*.json` i `runlm_forfining/`) hade 249 rätt och
  4 fel bland 158 svar ≥ 95 %.

**Att observera.** Två av de nio ändringarna avgörs av hur tolerant `runlm.same_word` är, som rättar alla dok5-svar.
- U 247: *stæinn* räknas som rätt mot *svæinn*.
- U 1156: appens *snarir* räknades som rätt mot *snorriR*.

Utan dessa två blir det 5 vunna och 2 förlorade, så nettot är detsamma (+3).

## 2. Kalibreringen

Provet är beskrivande (`tm25_kalibrering.py` → `tm25_kalibrering.json`). Det mäter två saker:
- **ECE:** den genomsnittliga skillnaden mellan sagd och verklig andel rätt, i tio lika breda intervall.
- **Brier:** det kvadrerade felet.

Lägre är bättre för båda.

### Maskeringsprovet, veck 1–4 (1 117 runstensluckor)

| | ECE | Brier | ≥ 95 %: svar / fel (rätt) |
|---|---|---|---|
| appen, `calibrate_gap` | 0,078 | 0,128 | 262 / 12 (95,4 %) |
| formelmodellen, `calibrate_gap` på p_word_formel | 0,076 | 0,125 | 248 / 7 (97,2 %) |
| formelmodellen, `calibrate_gap` på p_word_formel_renorm | 0,063 | 0,124 | 258 / 7 (97,3 %) |
| appen, `calibrate_words` (listkalibreringen) | 0,081 | 0,125 | 273 / 13 (95,2 %) |
| formelmodellen, `calibrate_words` | 0,078 | 0,124 | 250 / 8 (96,8 %) |

**Samma mönster för båda.** Mönstret i intervallen är detsamma för appen och formelmodellen:
- under 95 % säger båda för lite (sagt 0,23, rätt 0,30; sagt 0,67, rätt 0,81–0,83);
- vid ≥ 95 % säger båda något för mycket.

Kalibreringen är skattad på de dokumenterade luckornas nivå, inte maskeringsprovets.

**Omskattning prövad.** En logistisk omskattning, skattad på tre veck och prövad på det fjärde, sänker ECE lika mycket för
båda (0,078 → 0,037 och 0,076 → 0,037). Felet sitter alltså i nivåskillnaden mellan proven, inte i omrangordningen. I
maskeringsprovet gör formelmodellen inte kalibreringen sämre. De säkra svaren blir snarare säkrare.

### Dokumenterade luckor (361 runstensluckor)

| | ECE | Brier | ≥ 95 %: svar / fel |
|---|---|---|---|
| appen, `calibrate_words` | 0,028 | 0,096 | 158 / 2 |
| formelmodellen, `calibrate_words` | 0,055 | 0,109 | 141 / 2 |

- **Sämre kalibrering i dok5:** här är formelmodellens procent sämre kalibrerade.
  - I intervallet 0,5–0,8 säger den 0,65 men har 0,59 rätt.
  - Den förlorar 17 säkra svar som var rätt.
- **Appens siffra är för gynnsam:** appens listkalibrering är delvis skattad på just de dokumenterade luckorna (`dokalts`
  i tm19-tåget). Därför är appens ECE här delvis ett prov på samma data, och jämförelsen gynnar appen.
- **De säkraste svaren håller:** bland svaren ≥ 95 % är båda lika träffsäkra (98,7 % och 98,6 %).

### Bedömning och rekommendation

**Den nuvarande kalibreringen kan användas oförändrad, utan risk.** Den ger inte fler säkra fel i något av proven:
- dok5: 2 → 2;
- maskeringsprovet: 12 → 7.

**Men den är inte anpassad till de omrangordnade sannolikheterna.** Vikten för appens egen log-sannolikhet är under 1 i alla
veck (0,62–0,85), så omrangordningen gör fördelningen plattare. Listkalibreringen, som lärdes på appens skarpare
fördelning, ger därför lägre procent. Följderna i dok5:
- 17 färre svar ≥ 95 % (158 → 141), och alla de förlorade var rätt;
- ECE går från 0,028 till 0,055.

**Rekommendation:** skatta om listkalibreringen (`gap_list`) med formelmodellen påslagen innan appen byter, på samma sätt
som textmodel-19 gjorde:
1. Gör om indata med formelmodellen (`klass3` och `dokalts`).
2. Kör `runlm_list_calibrate --write` mot en egen fil, `tm25/runlm_calibration_tm25.json`.
3. Kör dok5 igen med den nya filen. Kravet är fortfarande ≥ 252 rätt och ≤ 2 säkra fel.

Kräver det för mycket kan textmodel-25 införas med den nuvarande kalibreringen. Priset är då färre svar ≥ 95 %, inte fler
fel. Valet mellan de två vägarna fattas inte här.

## Filer
- **Kod:**
  - `scripts/runlm_documented_test.py`: `--formel`, `--formel_l2`, `--formel_cache` och `--summary_formel`.
  - `scripts/luckprov.py`: `read_stone(formel_inputs=…)`.
  - `scripts/runlm_restore_test.py`: kan importeras, och körningen är oförändrad.
  - `src/runlm_formel.py`: `fit_fold`, uppdelad ur `rerank_fold` med samma utfall. Det är kontrollerat på `indata_f1` mot
    `prov_f1`.
- **Körningar:**
  - `tm25_kor_dok5.sh`;
  - `dok5_formel_f0–f4.json` och `dok5_formel_sammanfattning.json`;
  - `dok5_sim_f0–f4.json`, de simulerade luckorna;
  - `dok5_av_f2.json`, kontrollen med flaggan av.
- **Kalibreringen:** `tm25_kalibrering.py` och `tm25_kalibrering.json`.
