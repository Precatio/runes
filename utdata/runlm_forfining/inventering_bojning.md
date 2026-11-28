# Inventering: externa källor för böjning (stam + ändelse) till sannolikhetsmodellen (2026-11-28)

Underlag för den kommande låsta planen "namn med böjning ur grammatiken". Beskrivande, inget prov. Inga tunga jobb
kördes; webben lästes med låg takt. Lätta testinstallationer gjordes bara i en separat venv
(`/Volumes/2TB/Antigrvity/Runes/venvs/inventering`: cltk 0.1.121 utan beroenden, Morfessor 2.0.6, pyfoma 1.1.1), aldrig i
projektets `.venv`. Litteraturgenomgångens interna filer är inte lästa.

## Det viktigaste i korthet
- **Ingen färdig resurs ger runsvenska former i Rundatas normalisering** (æi, -R, -aR/-iR/-uR, ô). Allt som finns är
  fornisländskt/fornvästnordiskt (Menota, Wiktionary, Zoëga, CLTK, BÍN) eller klassisk fornsvenska (Språkbanken).
  Böjningslagret måste därför skrivas själva, som ett litet regelverk.
- **Bästa grund:** en egen generator i ren Python med ca 8 böjningsklasser, med regler ur Noreens *Altschwedische
  Grammatik* (1904, fri från upphovsrätt, 338 hänvisningar till "rschw." = runsvenska). Klasserna tilldelas ur Rundatas
  egna belagda former. Wiktionary/kaikki (fornvästnordiska), Menota och Språkbankens fornsvenska morfologi (`fsvm`) används
  som kontroll.
- **Bron finns redan i Rundata.** Fältet `normalization` är runsvenskt (ræisti, stæin, æftiR). `normalization_ows` är
  *fornvästnordiskt* (reisti, stein, eptir), alltså inte samma normalisering. De två fälten går ord för ord i alla
  5 621 inskrifter som har båda: 46 480 ordpar, 8 636 olika par. Det gör att västnordiska paradigm (Menota, Wiktionary)
  kan översättas till runsvensk stavning med inlärda motsvarigheter (ei→æi, r→R, ô→a/o).
- **Varning för planens förväntade vinst.** Av de 254 "rätt ord nådde aldrig förslagen"-felen i maskeringsprovet
  (app_f0–f4, runstenar) har **209 (82 %) en form som redan finns i träningsdelen**. Felet ligger alltså inte i att formen
  saknas. Bara **15 (6 %)** har stammen men inte formen, och av dem är ungefär 9 verkliga böjningsfall. 30 (12 %) är helt
  okända stammar, främst namn; där hjälper böjning inte.
  - Även en perfekt böjningsgenerator når därför högst ca 9–15 av 1 396 luckor (0,6–1,1 procentenheter), och bara om
    modellen sedan också rangordnar formen först.
  - Det mesta av "nådde aldrig fram" gäller stavningsvarianter av kända ord. Exempel: *buta/bunta* → *bonda* (nasal
    utelämnad) och *atala* → *atla*. Det talar för att planen bör ha ett realistiskt mål, och att böjningen gör mest nytta
    i ovanliga texter (Malt).

## 1. Menota (menota.org, katalogen via CLARINO/Corpuscle)
Katalogens JSON hämtades 2026-11-28. Den gamla adressen `menota.org/EN_katalog.xml` ger 404. Fem texter laddades ned som
stickprov.
- **Licens:** alla texter med angiven licens är **CC BY-SA 4.0**. Inga CC BY-, NC- eller låsta texter hittades.
  4 av 7 utdrag i läroboksdelen `menota-lln` saknar licensfält och är därför obekräftade; de dubblerar huvudarkivet.
- **Format:** TEI-XML. `<w lemma="…" me:msa="xNC gM nS cN sI">` med nivåerna `me:facs`/`me:dipl`/`me:norm`.
  - Lemman följer ONP:s stavning. `norm` är standardiserad fornisländska med ǫ, ǿ och ǽ.
  - Ingen massnedladdning finns. Varje text hämtas för sig via Corpuscles API (`get-session`, sedan
    `download-xml&corpus=menota&document-id=…`).
  - Filerna kräver Menotas entitetsfil. Allt taggat material är ca 600 MB XML.
- **Helt lemmatiserade och morfologiskt taggade (lemma + full msa), alla CC BY-SA 4.0:**
  - Fornisländska, 20 texter, ca 492 000 ord: AM 132 fol med Njála, Laxdœla, Egla m.fl.; Wolfenbüttel-Egla; Alexanders
    saga AM 519 a 4to; AM 677 4to; Vǫluspá GKS 2365 4to och några fragment. Alla har norm-nivå utom AM 178 fol.
  - Fornnorska, ca 402 000 ord: Konungs skuggsjá AM 243 bα fol, Homiliebok AM 619 4to, Barlaams saga, Thómass saga,
    Legendariska Óláfs saga, Strengleikar och Landslǫg Holm perg 34 4to (med norm).
  - Þiðriks saga Holm perg 4 fol: 115 000 ord.
  - Diplom (`menota-diploma`): 171 norska brev 1225–1310, 52 000 ord.
  - Runinskrifter (`menota-rune`): 97 norska, 1 170 ord.
  - **Summa: ca 1,06 miljoner ord**, varav ca 539 000 även har normaliserad nivå.
- **Antal par:** 24 437 lemman och 87 000–135 000 formtyper i huvudarkivet, med 2 958 msa-strängar. Uppskattningsvis
  60 000–90 000 unika tripplar (lemma + msa + normaliserad form). Det är beräknat på Corpuscles räkningar, inte räknat
  direkt.
- **Östnordiskt:**
  - Fornsvenska: Holm D 4 (Eufemiavisorna, 198 000 ord), Holm A 49 (Barlaam, 33 000), Holm A 10 och Holm A 80, alla från
    ca 1400–1550.
  - Forndanska: AM 28 8vo Codex Runicus (17 000 ord) och SKB A 120 Mariaklagan med runor (671 ord).
  - Alla är CC BY-SA 4.0, men har **bara ordklasstaggar (xNC utan kasus/numerus)** eller ingen msa alls. Holm A 49 är bara
    till 68 % lemmatiserad.
  - Äldre Västgötalagen och andra tidiga svenska lagar finns inte i Menota.
  - **Menota ger alltså böjningsformer bara på västnordiska.**
- **Släkt material:**
  - Menotec/PROIEL (`github.com/syntacticus/syntacticus-treebank-data`, mappen `menotec/`, CC BY-SA 4.0): ca 243 000
    fornnorska ord. Överlappar Menota, men *Pamphilus saga* är lemmatiserad bara här.
  - IcePaHC (CC BY 4.0 i CLARIN-IS-utgåvan): 283 000 ord före 1450, men i **modern isländsk stavning**. Mindre lämplig.
  - Ingen UD-trädbank för fornnordiska hittades.

## 2. Fornsvenska resurser (Språkbanken Text)
Licenserna är kontrollerade på sprakbanken.se och data via Karp v7 och Korps API.
- **Fornsvensk morfologi, `fsvm`:**
  - Lexikon "ur Söderwall och Schlyter", 41 958 ingångar, **CC BY 4.0**, LMF-XML 31,6 MB
    (`svn.spraakbanken.gu.se/sb-arkiv/pub/lmf/fsvm/fsvm.xml`).
  - **Bara ca 3 600 ingångar har en fullständig böjningstabell.** Nästan alla är svaga ord: *gata* 1 589, *biti* 1 421,
    *kyrkia* 224, *glæþi* 132, *landbo* 69.
  - Resten är ord utan tabell: 17 272 substantiv, 6 574 verb och 4 273 adjektiv.
  - Starka mönsterord finns bara i 1–2 exempel var (*son*, *faþir*, *fisker*, *foter*, *bondi*, *skip*). Personnamn saknas
    helt.
  - Tabellerna är rika på varianter. *biti*: sg ack *bita/bitæ*, pl nom *bitar/bitær*, pl dat *bitum/bitom*. De har
    också bestämda former, som är ointressanta för runstenar.
  - Stavningen är klassisk fornsvensk (þ, æ, -er), inte runsvensk -R.
- **Paradigmkoden, `fm-sblex`** (`github.com/spraakbanken/fm-sblex`, Haskell, **GPL-3.0**): `src/fsv/Rules.hs` innehåller
  ca 44 fornsvenska paradigmfunktioner för substantiv, adjektiv, pronomen och verb, med varianter som son/sun och
  syni/syne. Det är den östnordiska referens som ligger närmast. Den kan läsas som förlaga men ska inte kopieras in i ett
  öppet repo, eftersom GPL då följer med.
- **Söderwall och Schlyter:**
  - `soederwall`: 22 572 ingångar. `soederwall-supp`: 19 172. `schlyter`: 10 067. Alla är CC BY 4.0, i LMF-XML och Karp.
  - Ingångarna har uppslagsord, genus och citat med böjda former, men inga paradigm.
  - Söderwall finns också på Projekt Runeberg (`runeberg.org/svmtsprk/`) och archive.org (Public Domain Mark). OCR:en är
    bitvis bristfällig.
  - Supplementets sista del, O–Ö, slutfördes 1953–73, och dess upphovsrättsliga status är oklar.
- **Fornsvenska textbanken i Korp:**
  - Sju korpusar `FSV-*`, 3,09 miljoner ord, **CC BY 4.0**, nedladdningsbara som XML.bz2 (t.ex. `fsv-aldrelagar.xml.bz2`).
  - `msd` är **tomt (null)**. `lemma` och `lex` är tvetydiga uppslag mot fsvm (*sun* → son/sun), inte disambiguerad
    taggning.
  - Korpusen ger alltså inga kasus. Den duger för att räkna vilka ordformer som förekommer, inte för att para form med
    kasus.
- **Dalin** (62 975 ingångar) är 1800-talssvenska och irrelevant här.

## 3. Grammatiker fria från upphovsrätt
- **Noreen, *Altschwedische Grammatik mit Einschluss des Altgutnischen*** (Halle 1904; Noreen dog 1925, så verket är fritt
  i EU):
  - Exemplar på archive.org:
    - `altschwedischegr00noreuoft`: 680 s., NOT_IN_COPYRIGHT. Har PDF, `_djvu.txt` (1,8 MB) och hOCR med ordkoordinater.
    - `altschwedischeg00nore`: ABBYY-OCR.
    - `altschwedischeg00noregoog` (1897) är bara första häftet och saknar formlära.
  - Antikva, inte fraktur. Löptexten går att läsa.
  - **Paradigmtabellerna förstörs i OCR:**
    - Spalterna blandas, så att *skip/skips/skipi* hamnar skilt från *fisker/fisks/fiske/fisk*.
    - Specialtecken förvanskas: æ blir "ae"/"se", þ blir "]"/"J)".
    - Petitanmärkningarna (Anm.) är värst.
    - hOCR-koordinaterna skulle kunna återskapa spalterna, men det lönar sig inte.
  - **Runsvenskan är täckt:** "rschw." förekommer 338 gånger. Varje deklination anger avvikelsen, t.ex. att mask. nom. sg.
    och pl. ältest har *-R* resp. *-aR*, och § 283 beskriver övergången R → r. Runinskrifter citeras efter Liljegren.
  - Substantiven står i §§ 381–441 (s. 280 ff.); § 381 ger ändelsetabellen och § 382 paradigmen. Adjektiven står i
    §§ 448–469.
  - **Den är användbar som regelkälla att skriva av för hand, inte att tolka maskinellt.**
- **Noreen, *Altisländische und altnorwegische Grammatik*** (4:e uppl. 1923):
  - Exemplar: archive.org `altislndischeu00noreuoft`, NOT_IN_COPYRIGHT. Äldre fria upplagor från 1884, 1892 och 1903.
  - Paradigmen står i § 357 ff. OCR:en har samma problem.
  - Den täcker urnordiska -R, men har lite om runsvenska.
- **Övrigt:**
  - Wimmer, *Die Runenschrift* (1887): fri, men om skriften, inte formlära.
  - Brate, *Sverges runinskrifter* (1922): fri, men populär och utan paradigm.
  - **Wessén är skyddad till och med 2051**, inte 2041 som det stod i uppdraget (han dog 1981).
  - Gordons *An Introduction to Old Norse*: Gordons egen text (1927/1938) är fri i EU men finns bara som lån på
    archive.org; upplagan 1957 med Taylors revision är skyddad.
  - Barnes, *A New Introduction to Old Norse* (VSNR): gratis-PDF utan öppen licens, så använd den inte.

## 4. Ordböcker och maskinläsbara paradigm
- **Wiktionary via kaikki.org** (CC BY-SA 4.0 + GFDL):
  - Fornvästnordiska: `kaikki.org-dictionary-OldNorse.jsonl`, 37 MB, uttaget 2026-10-30. Ca **2 860 lemman har hela
    böjningstabeller**, med taggar för kasus och numerus. Fördelning: ca 2 030 substantiv, 640 verb, **125 namn** och
    60 pronomen; adjektivtabellerna fångas dåligt (71).
  - Mallarna har klassnamn: `non-decl-m-a` 554, `-n-a` 300, `-m-an` 217, `-f-on` 217, `-f-i` 142, `-m-u` 118.
  - Fornsvenska (`gmq-osw`): 8 MB, ca 890 lemman med tabeller, makronnormalisering (stēn/stēner, rēsa/rēsti). Minst ett
    fel finns: *stēnrin*.
  - Lua-modulerna som genererar tabellerna finns i `wiktionary-modules.tar`.
  - **kaikki märker språkfilerna "deprecated, will be removed"**, så en kopia bör sparas snart, för läsning och
    räkning.
- **Zoëga** (1910, fri):
  - Maskinläsbar i `github.com/stscoundrel/old-icelandic-zoega` (MIT för koden, texten är fri): 29 951 ingångar i JSON.
  - Nästan bara uppslagsord, ordklass och genus. Ca 1 040 ingångar har ändelser av typen "(-s, -ar)" och ca 800 har
    utskrivna former (*sonr*, *faðir*).
  - **Zoëga finns inte i `data/cache/literature`.** Där ligger bara de svenska verkregistren och `lexikon/`
    (runnamnslexikon).
  - CLTK:s `zoegas` (MIT) bygger på en digitalisering vars licens är oklar.
- **Cleasby–Vigfússon** (1874, fri):
  - `github.com/stscoundrel/cleasby-vigfusson-dictionary` (MIT), 35 207 ingångar.
  - Böjningsuppgifterna är utförliga men i prosa, och nämner ofta runformer, t.ex. *raisþi* "in the older Runic stones"
    och *sunr*.
  - old-norse.net har ett JSON-API men ingen massnedladdning.
- **ONP** (onp.ku.dk): licensen är **inte bekräftad**. Uppgifterna går isär mellan CC BY-SA 4.0 och CC BY-NC 4.0, och
  sajten spärrar skriptade anrop. Den bör kontrolleras i en vanlig webbläsare. Den täcker bara västnordisk prosa, så den
  har låg prioritet.

## 5. Verktyg
- **CLTK:**
  - Bara den gamla **0.1.121** (MIT) har `inflection/old_norse`. Nyare versioner saknar böjningsmodul: 1.x drar in torch,
    och 2.x bygger på språkmodeller.
  - Den kan köras med bara numpy och setuptools<81.
  - Den har starka/svaga substantiv per genus, där indata är nom. sg., gen. sg. och nom. pl., och verb.
  - **Den saknar u-, r- och nd-stammar och adjektiv**, och funktionerna skriver ut formerna i stället för att returnera
    dem.
  - Testade med verkliga anrop:
    - *steinn* blev rätt.
    - *Atli* gav plural *ötlum*.
    - *sonr* och *ketill* kraschade.
    - *faðir* gav None.
    - Versaler och runsvensk stavning (*stæinn*) avvisas.
    - Verben (*reisa*, *kalla*, *bíta*) blev rätt.
  - **Den är inte användbar för namn.** Hjälpfunktionerna för omljud och verb kan läsas som referens.
- **Morfessor 2.0.6** (BSD-2, ren Python, inga beroenden): på 1 300 namntyper delade den bra (*þor+steinn*, *guð+mundr*),
  men blandar in ändelser (*sig+trygg+r*). Den duger för att hitta namnleder om ändelserna först tas bort med regler.
  Insats: några timmar. Den hör mer till de okända stammarna än till böjningen.
- **FST:**
  - pyfoma (Apache-2.0, ren pip) fungerade direkt. En leksaksgenerator gav *stæinn/stæins*, *Ketill* och *Atli/Atla*.
  - foma (Apache-2.0) finns via brew.
  - pynini/OpenFst (Apache-2.0) finns bara via conda-forge för osx-arm64; pip-hjul finns bara för Linux.
  - HFST (LGPL/GPL, oklart vilken) har hjul bara för Python ≤ 3.12.
  - För ca 8 klasser är **vanlig Python enklast och lättast att granska**. pyfoma är ett alternativ om analys åt båda hållen
    behövs.
- **KenLM** (LGPL-2.1): inget hjul och ingen brew-formel, och bygget mot boost 1.92 är oprovat. Den tillför inget för en
  korpus av Rundatas storlek, så avstå.
- **Befintliga analysatorer:**
  - GiellaLT `lang-non` (CC BY 4.0): en handskriven fullformslista, inga paradigm. Ca 112 substantiv och 378 verb, med fel
    som *mennin*. Den duger högst som testdata.
  - Inget fornsvenskt GiellaLT-språk finns.
  - BÍN (modern isländska, CC BY-SA enligt Miðeinds paket, inte bekräftat på arnastofnun) har fulla paradigm för
    traditionella namn som *Þorsteinn* och *Ketill/Katli*. Den kan användas för att slå upp namnklass, t.ex. synkope, men
    stavningen är modern.
  - `spraakbanken/paradigmextract` (MIT) lär sig paradigm ur exempeltabeller. Den är användbar om ca 20 runsvenska tabeller
    skrivs för hand.
  - Inget färdigt fornnordiskt FST hittades.

## 6. Genomförbarhet: tio ord som modellen aldrig nådde
Underlag: `felanalys.json` och app_f0–f4, med samma 254 fel ("rätt ord inte bland förslagen"). Klassen avgörs mot
träningsdelen, alltså korpusen utan vecket själv, och jämförs med `rl.key`.

| Signum | Rätt ord | Roll | I träningen? | Vad krävs | Resurs som räcker |
|---|---|---|---|---|---|
| U 214 | *holms* | gen. av *holmr*, a-stam m. | stam (holm, holmr, holmi) | a-stam: -R → -s | egen regel (Noreen § 382 *fisker*); Wiktionary `non-decl-m-a` |
| Ög 20 | *Kiulak* | ack. av *KiulakR* | nom. *kiulakr* | a-stam ack. = stam | egen regel; vilken a-stamtabell som helst |
| Vg 175 | *RefR* | nom., bara ack. *ref* belagd | ack. *ref* | a-stam nom. +R | egen regel (rschw. -R) |
| N 186 | *Þorlafr* | nom., bara ack. *Þorlaf* belagd | ack. | a-stam nom. +r (norskt) | egen regel; Menota (fvn. namn) |
| Vg 118 | *Svæinung* | ack. av *SvæinungR* | nom. *svenungr* | a-stam ack. | egen regel |
| Vs 17 | *Tiðfrið* | ack. av *TiðfriðR* (kvinna) | nom. | stark fem. (i/ō): ack. = stam | egen regel; Wiktionary `non-decl-f-i` |
| Sö 304 | *Orøkiu* | ack. av *Orøkia*, svag mask. på -a | nom. *orokia* | svag mask. -a → -u | egen regel; Wiktionary-paradigm för svaga mask. på -a; fsvm *kyrkia* (fem.) visar ändelsen -iu |
| Sö 163 | *snialla* | ack. pl. mask. av adj. *sniallr* | *snialan*, *snialir* | stark adj. ack. pl. -a | egen adjektivklass (Noreen §§ 448 ff.); fsvm *langer* |
| N 29 | *lôndum* | dat. pl. av *land* (n.) | *londu* | a-stam n. dat. pl. med u-omljud | egen regel + omljudsregel; Menota/Wiktionary *land* |
| DR 218 | *Spærlu* | ack. av *Spærla* (svag mask.) | **nej**, varken stam eller form | ny namnstam | ingen böjningsresurs; kräver namnlexikon |
| Ög 119 | *Sigdan* | nom. namn | **nej** | ny namnstam | ingen; namnleder (Morfessor) + lexikon |
| Vg 45 | *Serla* | ack. av *Særli/Serli* | **nej** | ny namnstam | ingen |
| U 361 | *Atla* | ack./namn | **ja, formen finns** (5 ggr) | inget; felet är stavningen *atala* | inte böjning |
| Vg 18 | *bonda* | ack. av *bondi* | **ja** (145 ggr) | inget; stavningen *buta* (nasal utelämnad) | inte böjning |

Hela de 254 felen fördelar sig så här:
- **Formen finns redan i träningen:** 209, varav 102 namn.
- **Stammen finns, formen inte:** 15, varav 13 namn. Ungefär 9 av dem är verklig böjning, som raderna ovan. Resten är
  lösa träffar, som *auki* ~ *ok*.
- **Varken stam eller form finns:** 30, varav 18 namn.

**Alla nio verkliga böjningsfall klaras av ca 8 handskrivna runsvenska klasser.** Dessa är:
- a-stam mask. med -R/-r, inklusive R-assimilation (*stæinn*, *Ketill*/*Katli*);
- ja-stam mask. (-iR);
- i- och u-stam mask. (*sun*/*syni*/*sunu*);
- r-stam (*faðiR*, med pluralen *bræðr*);
- svag mask. på -i (*Atli*/*Atla*) och på -a (*Orøkia*/*Orøkiu*);
- stark och svag fem. (*Guðlaug*; *-a*/*-u*);
- nd-stam (*bondi*, *boandi*);
- stark adjektivböjning.

## Rekommendation (rangordnad)
1. **Bygg en egen runsvensk paradigmgenerator i ren Python.**
   - Regler: Noreen 1904 §§ 381–469 med rschw.-anmärkningarna.
   - Klasser: ändelsen och de belagda formerna i Rundatas `normalization` avgör klassen.
   - Licens: egen kod; Noreen är fri från upphovsrätt.
   - Insats: 2–4 dagar till en testad kärna med ca 8 klasser och omljuds- och R-regler.
   - Väntad täckning: alla verkliga böjningsfall i maskeringsprovet, alltså ca 9 luckor (högst 15) av 1 396. Vinsten i
     provet är därför högst ca 1 procentenhet. Störst nytta väntas för ovanliga texter (Malt, *uifrþuR*).
2. **Kontrollera och klassa med Wiktionary/kaikki och Menota, via Rundatas egen brygga.**
   - Wiktionary/kaikki: fornvästnordiska, ca 2 860 lemman med tabeller, varav 125 namn. CC BY-SA 4.0.
   - Menota: ca 1,06 miljoner taggade ord, uppskattningsvis 60 000–90 000 tripplar (lemma + msa + form). CC BY-SA 4.0.
   - Bryggan är `normalization_ows` ↔ `normalization`: 46 480 ordpar i linje.
   - Användning: slå upp stamklass för namnleder (*-stæinn*, *-biorn*, *-ulfR*, *-friðr*, *-laug*) och kontrollera
     generatorns ändelser mot belagda kasusformer. Materialet läses och räknas bara; det publiceras inte vidare.
   - Insats: 1–2 dagar.
   - Språkbankens `fsvm` (CC BY 4.0) och `fm-sblex` Rules.hs (GPL-3, bara läsning) fungerar som östnordisk
     variantreferens, främst för de svaga klasserna.
3. **Avstå:** CLTK (trasig för namn), KenLM, pynini, HFST och GiellaLT `lang-non`. Morfessor och namnlexikon hör till
   frågan om okända stammar (de 30 fallen), inte till böjningen; tm23 med Petersons namn var redan negativ.
4. **Till planen:** felanalysen visar att 82 % av "nådde aldrig fram" redan finns som form i träningen. Där ligger felet i
   att stavningsvarianter inte kopplas till kända ord (nasalutelämning *buta* → *bonda*, *atala* → *atla*). Ett sådant
   stavningslager kan ge mer än böjningen, och bör övervägas som eget spår eller som huvudmått bredvid böjningen.

## Källor
- Menota: https://clarino.uib.no/menota/catalogue/menota, API https://clarino.uib.no/korpuskel-api/rest och handboken
  https://www.menota.org/HB3_ch10.xml och HB3_ch11.xml.
- Menotec/PROIEL: https://github.com/syntacticus/syntacticus-treebank-data. IcePaHC:
  https://repository.clarin.is/repository/xmlui/handle/20.500.12537/325.
- Språkbanken: https://sprakbanken.se/resurser/fsvm, /soederwall, /schlyter och /fsv-aldrelagar. Karp v7:
  https://spraakbanken4.it.gu.se/karp/v7/ (query och stats/fsvm/paradigm). Korp v8:
  https://ws.spraakbanken.gu.se/ws/korp/v8/. Paradigmkod: https://github.com/spraakbanken/fm-sblex.
- Noreen: https://archive.org/details/altschwedischegr00noreuoft och
  https://archive.org/details/altislndischeu00noreuoft.
- Wiktionary/kaikki: https://kaikki.org/dictionary/Old%20Norse/ och https://kaikki.org/dictionary/Old%20Swedish/.
- Zoëga: https://github.com/stscoundrel/old-icelandic-zoega. Cleasby–Vigfússon:
  https://github.com/stscoundrel/cleasby-vigfusson-dictionary. ONP: https://onp.ku.dk (licensen inte bekräftad).
- Verktyg: https://github.com/cltk/cltk (0.1.121), https://github.com/aalto-speech/morfessor,
  https://github.com/mhulden/pyfoma, https://github.com/kpu/kenlm, https://github.com/giellalt/lang-non och
  https://github.com/spraakbanken/paradigmextract.
- Genomförbarhetsskript (utanför repot):
  `/private/tmp/claude-501/-Volumes-2TB-Antigrvity-Runes/dc601a3f-7a84-4907-9e05-bd83edeaf1fa/scratchpad/inv_scripts/feas.py`.
  Utdata: `feas_rows.json` i samma mapp.
