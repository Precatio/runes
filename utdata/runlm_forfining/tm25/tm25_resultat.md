# textmodel-25: formelmodellen (crib) – provet håller (2026-11-28)

Plan `analysplaner/2026-11-28-formelmodellen-tm25.md` (sha eb6d6962). Kod e93b5eb (`src/runlm_formel.py`, av som
standard). Valet på veck 0 (b99884d) blev båda inslagen med L2 = 1. Provet kördes på veck 1–4 med `tm25_kor_prov.sh`, och
utfallet står i `tm25_sammanfattning.json`.

## Provet (veck 1–4, mot app_f1–f4, bara runstenar)
1. **Nåbara luckor** (rätt ord bland appens tio bästa): 894. 27 vunna och 19 förlorade. ✓
2. **Alla luckor:** 1 118. 27 vunna och 19 förlorade, netto +8. ✓
3. **Svar ≥ 95 %** (tm19:s kalibrering): 262 svar med 12 fel blev 248 svar med 7 fel. Ett av felen är nytt. ✓
4. **Korta luckor** (1–2 runor): 12 nya rätt och 4 nya fel. ✓

**Alla fyra villkoren håller.**

## Beskrivande
- **Per typ.** Av felen av typen "fel val bland förslagen" rättades:
  - verbens numerus: 12 av 29;
  - övrigt: 14 av 90;
  - namn: 1 av 31;
  - prepositioner: 0 av 3.
- **Nya fel bland de luckor appen hade rätt:**
  - verb: 5 av 84;
  - namn: 8 av 81;
  - övrigt: 6 av 494;
  - prepositioner: 0 av 82.
- **Bedömningen med `same_word`:** 799 rätt blev 804. Den döljer vinsterna i verbens numerus, eftersom *ræisti* och
  *ræistu* räknas som samma ord.
- **Storleken:** ungefär +0,7 procentenheter rätt ord, och färre fel bland de säkra svaren.

## Nästa steg enligt planen (innan appen byter)
1. **dok5** (361 dokumenterade luckor) med formelmodellen: inte färre än 252 rätt och högst 2 fel bland svar ≥ 95 %.
   `runlm_documented_test.py` behöver flaggan.
2. **Kalibreringen** av svaren ses över, eftersom omrangordningen ändrar sannolikheterna.
