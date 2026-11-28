# Analysplan: textmodel-25 – formelmodellen ("crib") för valet bland förslagen

Skriven och låst 2026-11-28, innan formelmodellen är byggd eller prövad. Bygger på felanalysen
(`utdata/runlm_forfining/felanalys/felanalys.md`, f55d0c7): 38 % av felen i maskeringsprovet gäller luckor där det rätta
ordet fanns bland modellens förslag men inte valdes, till exempel *ræisti* mot *ræistu* och *syniR* mot *æftiR*. Det är
fel i ordföljd och kongruens som ordparsmodellen (bigram) inte ser. textmodel-24 (böjning) var negativ.

## Idén (från kryptologin)
En "crib" är en känd, sannolik klartext. Runstenens formel (*X ok Y ræistu stæin þennsi æftiR Z, faður sinn*) är en sådan.
Formelmodellen omrangordnar modellens egna förslag till en lucka. Den lägger inte till nya ord.

1. **Platsen i formeln:** P(ord | närmaste kända formelord till vänster eller höger och avståndet dit). Formelorden är de 30
   vanligaste orden i träningen, till exempel *stæin*, *þennsi*, *æftiR*, *sinn*, *ræisa* och *auk/ok*. Modellen räknas
   ur träningsstenarnas text med utjämning.
2. **Kongruens:** för verbformerna i förslagen (singular mot plural, till exempel *ræisti/ræistu*, *let/letu*,
   *gærði/gærðu*) vägs in hur många resare texten före verbet visar. Måttet är antalet namn eller förslag på namn före
   verbet, och om *ok/auk* står mellan dem. Sambandet lärs ur träningsstenarna.
3. **Sammanvägningen:** en logistisk omrangordning per lucka (villkorad logit över förslagen). Den har tre inslag:
   log-sannolikheten från appens modell, platsmodellens log-sannolikhet och kongruensen. Vikterna skattas på simulerade
   luckor i veckets träningsstenar (ord maskeras där på samma sätt som i provet). Läckspärr: inget från provstenarna.
- **Bara de 10 bästa förslagen** från appens modell omrangordnas, och sannolikheterna normeras om över dem.

## Mätningen (rättas öppet, lika för alla)
Felanalysen visade att 5 % av felen är samma ord i en annan normalisering, till exempel *sten* mot *stæin*.
- **Huvudbedömningen** är densamma som tidigare (`word_ok`), så att jämförelsen med textmodel-19 gäller.
- **Beskrivande:** samma jämförelse där samma ord i en annan normalisering (`runlm.same_word`) räknas som rätt, för båda
  modellerna.

## Val av inställning (veck 0, innan provet)
- **Rutnät:**
  - inslag: platsmodell, kongruens, båda;
  - regularisering: L2 ∈ {0,1, 1, 10};
  - nio kombinationer.
- **Körning:** maskeringsprovet med appens flaggor (`APP=…` i `utdata/runlm_forfining/tm23/tm23_kor.sh`) och omrangordningen,
  på veck 0, mot `app_f0`.
- **Valet:** den kombination som ger flest vunna minus förlorade luckor bland de nåbara luckorna (se nedan), utan nya säkra
  fel. Vid lika väljs den enklaste (först färre inslag, sedan starkare regularisering). Ger ingen kombination fler vunna än
  förlorade stoppas arbetet, och det redovisas som negativt.
- **Valet skrivs och committas** innan veck 1–4 körs.

## Provet (veck 1–4)
- **Huvudmått:** nåbara luckor, det vill säga luckor där det rätta ordet finns bland appens 10 bästa förslag. Båda slagen
  räknas, bara runstenar. Vunna och förlorade jämförs parvis per lucka mot `app_f1–f4`.
- **Håller** när alla fyra gäller, som i tm23 och tm24:
  1. fler vunna än förlorade nåbara luckor över veck 1–4;
  2. alla luckor: vunna minus förlorade ≥ 0;
  3. svar ≥ 95 % (tm19:s kalibrering): inte fler fel än i app;
  4. korta luckor (1–2 runor): inte fler nya fel än nya rätt.
- **Därefter dokumenterade luckor:** dok5 (361 luckor) får inte ge färre än 252 rätt eller fler än 2 fel bland svar ≥ 95 %.
- **Först då** slås formelmodellen på i appen som textmodel-25. Kalibreringen av svaren ses över innan dess, eftersom
  omrangordningen ändrar sannolikheterna.

## Beskrivande (oavsett utfall)
- Hur många av felen av typen "fel val bland förslagen" som rättas, och hur många nya som uppstår, per typ (verbens numerus,
  prepositioner, namn).
- Bedömningen med `same_word` för båda modellerna.

## Vad som inte får göras
- Ingen inställning väljs på veck 1–4.
- Inga ord läggs till: bara valet bland appens förslag ändras.
- Inget från provstenarna används i träningen av omrangordningen.

## Utdata
- **Kod:** `src/runlm.py` eller en ny modul `src/runlm_formel.py` (av som standard), en flagga i
  `scripts/runlm_restore_test.py` och tester.
- **Körningar:** `utdata/runlm_forfining/tm25/` med skript, val och resultat.
