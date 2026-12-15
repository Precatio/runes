# Analysplan: textmodel-26 – buggfixar i runlm och utbyggd formelmodell (v2)

Skriven och låst 2026-12-08, innan ändringarna är implementerade eller prövade. Bygger på genomgången av `src/runlm.py`,
`src/runlm_formel.py`, felanalysen (`utdata/runlm_forfining/felanalys/felanalys.md`) samt diagnostik enbart på veck 0
(`val_both_1_f0.json`) och den publicerade sammanfattningen av `textmodel-25` (`tm25_resultat.md`).

## 1. Ändringarna (två lager, båda av som standard tills provet håller)

### Del A: Buggfixar i `src/runlm.py` (`--tm26_fixes`, dvs. `clean_lemma=True` och `fix_cands=True`)
1. **Ren lemma-gruppering (`clean_lemma=True`):**
   - `lemma_of` nycklas på `key(w)` i stället för rå ordform (så att `stæin`/`sten` och `gærði`/`gærþi` aldrig splittras).
   - Två nycklar `(k1, k2)` (`len >= 3`, minst 4 belägg vardera) slås bara ihop när de har samma första bokstav,
     `_lev(k1, k2) == 1`, minst en gemensam stavning med `>= 2` belägg och `>= 15 %` andel hos båda orden, samt
     stavningskosinus `>= 0,60`.
   - Sammanslagning sker bara om alla par i den nya komponenten har `_lev <= 2` (hindrar transitiv kedjning som dagens
     15-ordskluster `"sen"` med `stæin`/`sinn`/`sun`/`svæin`/`sva` och klustret `goðan`/`guð`).
2. **Kandidatgenereringen i `restore()` (`fix_cands=True`):**
   - **Sammansatta namn (`§…`) i sammanhanget:** när `next_w` börjar med `§` används `model.p_name(w)` i stället för
     `model.p_word(next_w, w)` (som returnerade `0,0` och slog ut all kontextrankning). När `prev_w` börjar med `§`
     används `model.p_after_name(w)`, lärd ur ord direkt efter `"`-märkta namn i träningen (utjämnad mot unigram).
   - **Odelade rungrupper:** `prev_w` används när `a == g0` (även när `a > 0`) och `next_w` när `b == g1` (även när
     `b < len(g)`), eftersom `reading0` redan segmenterat runorna före och efter luckan.
   - **Orddiversitet i `n_cands`:** varje lemma får högst `3` stavningar i första urvalet av `n_cands` kandidater;
     övriga stavningar fylls på efteråt om platser finns kvar. På så vis tränger mångstavade formelord inte ut andra
     ord före poängsättningen i `SplitText`.

### Del B: Utbyggd formelmodell v2 i `src/runlm_formel.py`
Omrangordnar fortfarande bara appens 10 bästa förslag med en villkorad logit (L2-straff mot `β₀ = (1, 0, …, 0)` skattad på
simulerade luckor i 4 × 40 träningsstenar, varje grupp utanför sin inre modell; läckspärr mot provstenar).

1. **Platsmodell v2 (`pos_v2`):**
   - `formula_words`: de 30 vanligaste *icke-namn-orden* (`name_share < 0,5`), så egennamn (`sven`, `biorn`) inte blir
     formelankare.
   - Alla namn (`is_name`) mappas till klassen `<NAME>` i platsmodellen. Modellen skiljer då namn från icke-namn utan
     att straffa ovanliga namn mot vanliga (rättar tm25:s namnregression).
   - Både närmaste vänster- och närmaste högerankare används (0,5 vikt vardera när båda finns).
2. **Utökad grammatisk kongruens (`agree_v2`):**
   Tre skalära log-oddskvoter lärda ur alla träningsstenar (utjämnade mot respektive basfrekvens):
   - *Verbens numerus (`sg`/`pl`):* `evidence2` känner även igen plurala pronomen/appositioner (`þæiR`, `þau`, `þaun`,
     `brøðr`, `syniR`, `møðgur`, `systr`, `alliR`, `tveir`) och singulära (`hann`, `hon`, `faðiR`, `moðiR`, `broðiR`,
     `sun`, `kuna`, `smiþr`, `kunungR`), och bryter vid satsgränser (`sinn`, `sina`, `æftiR`, `at`, finita verb).
   - *Hjälpverb / infinitiv / finit (`mood`):* `P(verb_typ ∈ {fin, inf, aux} | aux_före, inf_efter)`, där `aux_före`
     kollar `let`/`letu`/`lata`/`bað`/`baðu` inom 1–4 ord till vänster utan mellanliggande finit verb, och `inf_efter`
     kollar infinitiv direkt till höger.
   - *Nominal-/possessivkongruens (`np_agree`):* `P(np_klass ∈ {masc_sg, fem_sg, pl} | poss_efter, namn_före)` för
     släktskapsord givet `sinn`/`sina`/`sitt` direkt efter och föregående namnkedja (`2+ok`).
3. **Skip-bigram (`skip`):**
   - Medelvärde av utjämnad `log P(w_cls | ctx_cls, offset)` över kända grannar på avstånd `offset ∈ {-3, -2, +2, +3}`
     (där namn mappas till `<NAME>`, utjämning `BETA_SKIP = 15,0`).
4. **Traktens formelvana (`area`):**
   - `log P(w_cls | area) − log P(w_cls)` med Dirichlet-utjämning (`BETA_AREA = 20,0`), 0 för `<NAME>`.

## 2. Mätning (öppen och identisk för alla modeller)
Eftersom `clean_lemma` ändrar modellens interna `lemma_base` får rättningen inte bero på respektive modells egen `lemma_base`.
- **Huvudmått (`key_ok`):** `runlm.key(pred) == runlm.key(gold)` — tillämpat identiskt på `app` (`textmodel-19`),
  `tm25` och `tm26`.
- **Beskrivande kontrollmått:**
  - `same_word` (`runlm.same_word(pred, gold)`) för alla modeller;
  - `legacy_ok` (respektive körnings `word_ok`) redovisat öppet bredvid;
  - nåbara luckor (rätt `key` bland topp 10) och per typ (verbens numerus, preposition, namn, övrigt).

## 3. Val av inställning (enbart på veck 0)
- **Rutnät (med `--tm26_fixes` påslagen):**
  - inslag: `v2_core` (`pos_v2 + agree_v2`), `v2_skip` (`+ skip`), `v2_area` (`+ area`), `v2_full` (`+ skip + area`);
  - regularisering: `L2 ∈ {0,5, 1, 3, 10}`;
  - 16 kombinationer, plus kontrollkörningar av enbart `--tm26_fixes` (utan formel) och `--tm26_fixes` + tm25:s `both`.
- **Urvalsregel:** flest vunna minus förlorade runstensluckor (`key_ok`, alla luckor) mot `app_f0`, utan fler säkra fel
  (svar `≥ 95 %` med tm19:s `calibrate_gap`). Vid lika väljs färre inslag, sedan större L2. Ger ingen kombination fler
  vunna än förlorade stoppas arbetet och redovisas som negativt.
- **Valet sparas i `utdata/runlm_forfining/tm26/val_val.json` innan veck 1–4 körs.**

## 4. Provet (veck 1–4, helt orörda under urvalet)
Bara runstenar, parvis per lucka mot `app_f1–4` och mot `tm25/prov_f1–4`:
- **Håller** när alla fyra gäller:
  1. fler vunna än förlorade luckor (`key_ok`, alla runstensluckor) mot `app_f1–4`;
  2. fler vunna än förlorade luckor (`key_ok`, alla runstensluckor) även mot `tm25/prov_f1–4`;
  3. svar `≥ 95 %` (tm19:s `calibrate_gap`): inte fler fel än i `app_f1–4`;
  4. korta luckor (1–2 runor, `key_ok`): inte fler nya fel än nya rätt mot `app_f1–4`.
- **Därefter dokumenterade luckor (`dok5`, 361 runstensluckor):**
  - Får inte ge färre än `252` rätt eller fler än `2` fel bland svar `≥ 95 %` (redovisas även mot `tm25`:s `255` rätt).

## 5. Vad som inte får göras
- Ingen inställning väljs eller justeras på veck 1–4.
- Inget från provstenarna används i träningen av `Model`, `Counts` eller omrangordningen.
- `src/textmodel.py` och den levande kalibreringen ändras inte förrän både provet och `dok5` har hållit och användaren
  godkänt bytet.

## 6. Utdata
- **Kod:** `src/runlm.py` (`clean_lemma`, `fix_cands`, av som standard), `src/runlm_formel.py` (`v2_*`, av som standard),
  flaggor i `scripts/runlm_restore_test.py` och `scripts/runlm_documented_test.py`, samt tester.
- **Körningar:** `utdata/runlm_forfining/tm26/` med körskript, jämförelseskript, `val_val.json`, sammanfattning och
  resultatrapport.
