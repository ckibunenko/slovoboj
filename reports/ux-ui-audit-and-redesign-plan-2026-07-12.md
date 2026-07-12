# Slovoboj — UX/UI audit i plan redizajna

Datum: 12. jul 2026.  
Auditirano: desktop 1440 × 900 i mobilni prikaz približno 345 × 688.  
Rute i tokovi: `/`, `/igraj`, `/pravila`, `/botovi`, `/recnici`, `/partije`, `/igra`, nepostojeća ruta, mobilni meni, AI setup modal i profil.

## Izvršni rezime

Slovoboj trenutno nema jedan dizajn sistem, već tri vizuelna sistema postavljena jedan preko drugog:

1. `style.css` — originalni gameplay, modali i veliki deo osnovnih komponenti;
2. `landing-v3.css` — editorial/premium početna sa serifnom tipografijom;
3. `production.css` — naknadno stilizovane unutrašnje stranice sa drugačijom tipografijom, karticama i dugmadima.

Zbog toga početna, sadržajne stranice, setup modal i tabla deluju kao četiri različita proizvoda. Razlikuju se tipografija, radijusi, gustina, ponašanje dugmadi, širina sadržaja, način korišćenja boje i mobilna logika. Dalje dodavanje izolovanih CSS pravila samo bi povećalo problem. Potreban je mali, eksplicitan dizajn sistem i postepena migracija svih površina na njega.

Pored vizuelne nedoslednosti postoje i funkcionalni UX problemi visokog prioriteta: donji deo mobilnog menija je prekriven sadržajem, direktno otvaranje aktivne igre daje praznu tablu/rack/score panel, mobilni setup modal ima unutrašnji horizontalni overflow i predugačak tok, a nepostojeća ruta prikazuje sirov JSON.

## Prioriteti

### P0 — blokira korišćenje ili stvara pogrešno stanje

#### 1. Mobilni meni je fizički prekriven sadržajem

Na mobilnom prikazu meni zauzima prostor od približno `y=66` do `y=279`, ali nema odgovarajući stacking context. Provera tačaka u donjoj polovini menija vraća `.page-masthead`, a ne dugmad menija. Vizuelno se vide samo prve stavke, dok su „Moje partije“ i „Igraj“ iza sadržaja.

Posledice:

- glavna navigacija nije pouzdano klikabilna;
- korisnik dobija utisak da meni ima samo dve stavke;
- problem se ponavlja na svim sadržajnim stranicama.

Popravka:

- mobilni meni postaviti u sopstveni overlay sloj sa eksplicitnim `z-index` tokenom;
- dodati backdrop i zaključavanje skrola stranice;
- meni mora imati širinu ekrana i jasnu listu svih glavnih destinacija;
- zatvarati ga izborom stavke, klikom na backdrop i tasterom Escape;
- „Rečnici“ mora biti prisutan i na mobilnom, jer je trenutno sakriven zajedno sa desktop kontrolom.

Kriterijum prihvatanja: svaka stavka je vidljiva i `elementFromPoint` u centru dugmeta vraća to dugme na širinama 320–900 px.

#### 2. Direktno otvaranje `/igra` ne renderuje aktivno stanje

Server vraća aktivnu AI partiju sa popunjenom tablom, sedam pločica, rezultatom 150:36 i istorijom. Ipak, nakon direktnog otvaranja `/igra` DOM sadrži 225 ćelija, ali nijedno odigrano slovo, rack ima 0 elemenata, a desni panel prikazuje samo „TOK PARTIJE“.

Ovo je lifecycle/routing problem, ne samo vizuelni problem. Najverovatniji uzrok je da lokalna aktivna partija poziva prikaz igre bez obaveznog `renderAll()` koraka koji online tok ima.

Popravka:

- objediniti inicijalizaciju lokalne, AI i online igre u jednu funkciju;
- svaki ulazak u game view mora da prođe kroz `load state → validate → render → show`;
- prikazati skeleton/loading stanje dok podaci nisu spremni;
- nikada ne prikazivati praznu tablu kao da je validna aktivna partija;
- dodati regresioni test za refresh i direktan ulazak na `/igra`.

Kriterijum prihvatanja: refresh aktivne lokalne/AI partije prikazuje iste pločice, rack, rezultat, potez i istoriju koje vraća `/api/state`.

#### 3. Mobilni setup modal je desktop forma ugurana u 326 px

Na mobilnom uređaju setup kartica je približno `326 × 647 px`, dok je njen sadržaj visok oko `1415 px`. Postoji i unutrašnji horizontalni overflow od oko 10 px. Informativni AI panel zauzima veliki prvi deo modala, a glavna akcija je daleko ispod početnog viewporta.

Popravka:

- mobilni setup pretvoriti u stvarni wizard:
  1. režim/protivnik,
  2. dužina i rečnik,
  3. pregled i pokretanje;
- levi desktop panel na mobilnom svesti na kompaktan header od 72–96 px;
- primarnu akciju držati u sticky footeru modala;
- samo sadržaj koraka sme da skroluje;
- ukloniti fiksne širine i proveriti 320 px kao minimalnu širinu.

Kriterijum prihvatanja: `scrollWidth === clientWidth`, primarna akcija je uvek dostupna, a korisnik u jednom koraku vidi najviše jednu grupu odluka.

### P1 — veliki uticaj na navigaciju, razumevanje i konverziju

#### 4. Nepostojeća ruta prikazuje sirov JSON

Otvaranje nepoznate rute ne prikazuje dizajniranu 404 stranicu iz frontenda, već browser prikaz JSON odgovora:

```json
{"ok": false, "message": "Ne postoji"}
```

Popravka: server treba da razlikuje `/api/*` od SPA ruta. Za nepoznatu web rutu vratiti `index.html` sa statusom 404 ili server-renderovanu brendiranu 404 stranicu. Sačuvati JSON samo za nepoznate API rute.

#### 5. Mobilna početna je predugačka i ponavlja iste odluke

Izmerena visina početne je oko 6800 px na viewportu visine 688 px:

- hero: oko 1000 px;
- izbor režima: oko 1300 px;
- bot sekcija: oko 2530 px;
- rečnici: oko 1010 px.

Hero CTA, izbor režima, bot kartice i završni CTA više puta nude istu akciju. Korisnik mora da prođe kroz marketing katalog pre nego što ponovo dobije jednostavan izbor igre.

Popravka:

- mobilni hero zadržati u najviše 1.1 viewporta;
- orbitalni prikaz svesti na dekorativnih 180–220 px ili ga sakriti posle prvog viewporta;
- tri režima prikazati kao kompaktne kartice visine 120–150 px;
- na početnoj prikazati dva preporučena bota + „Svi botovi“;
- rečnike svesti na jednu uporednu komponentu i link ka detaljima;
- ukloniti ponovljene CTA poruke koje vode na isti tok.

Kriterijum prihvatanja: mobilna početna do footera ne prelazi približno 4200 px bez gubitka ključnih informacija.

#### 6. Primarne akcije igre su ispod desktop prevoja

Na 1440 × 900 tabla je visoka 700 px, rack počinje oko `y=871`, a akcije oko `y=940`. Korisnik ne vidi „Potvrdi“, „Vrati“, „Zameni“ i „Preskoči“ bez skrola, iako su to najvažnije kontrole partije.

Popravka:

- game shell mora da stane u `100dvh - header` na desktopu;
- tabla koristiti `min(available-height, available-width)` umesto fiksnog cilja od 700 px;
- rack i akcije spojiti u sticky/fixed action dock ispod table;
- desni panel skroluje nezavisno samo kada je potrebno;
- „Potvrdi“ mora biti vizuelno dominantna, a destruktivne/sekundarne akcije grupisane odvojeno.

#### 7. Mobilni header troši previše prostora

Header na malom ekranu je visok oko 104 px, približno 15% viewporta visine 688 px, iako prikazuje samo logo i dugme „Meni“.

Popravka: visina 64–72 px, logo pločica 36–40 px, jedna menu kontrola od najmanje 44 px. Izbegavati dvoredni header bez sadržaja u drugom redu.

#### 8. Profil modal na mobilnom deluje kao neprirodan, odsečen bottom sheet

Profil se otvara kao kartica širine oko 326 px sa velikom praznom zatamnjenom zonom iznad. Hijerarhija se takmiči sa sadržajem stranice iza, a tabovi, nadimak i empty state su sabijeni u mali panel.

Popravka:

- koristiti pravi full-height mobilni sheet (`inset: 0`, zaobljenje samo gore) ili zasebnu `/partije/profil` rutu;
- naslov i zatvaranje u sticky header;
- tabovi sticky ispod headera;
- ukloniti dupliranje: `/partije` već objašnjava iste tri kategorije koje modal ponavlja.

#### 9. Dekoracija zagađuje accessibility tree

Screen reader snapshot čita orbitalna slova i poene, nizove „? ? ? ?“, „✓ ✓ ✓“, strelice i znak `♪`. To produžava navigaciju i skriva stvarnu strukturu stranice.

Popravka:

- svu čisto dekorativnu grafiku označiti sa `aria-hidden="true"`;
- ikone unutar dugmadi sakriti od accessibility tree-a;
- dugmetu za zvuk dati samo jedno jasno ime i `aria-pressed`;
- premium oznake table zadržati u opisu table, ne kao desetine nepovezanih generičkih elemenata;
- proveriti redosled fokusa i focus trap u svim modalima.

#### 10. Navigacija je sastavljena od dugmadi umesto pravih linkova

Javne stranice koriste dugmad i `history.pushState` za navigaciju. Time korisnik gubi standardne mogućnosti linka, status URL-a, otvaranje u novom tabu i bolju semantiku.

Popravka: javne destinacije renderovati kao `<a href>` elemente, a JavaScript koristiti samo za progressive enhancement. Dugmad zadržati za akcije koje menjaju stanje ili otvaraju modal.

### P2 — vizuelna kohezija i kvalitet završne obrade

#### 11. Tipografija menja identitet između površina

- početna: Georgia kao glavni editorial display font;
- sadržajne stranice: sistemski sans-serif za H1 veličine oko 101 px;
- setup modal: ponovo Georgia + sans;
- gameplay: treći odnos veličina i težina.

Rezultat je osećaj da su stranice nastale iz različitih template-a.

Preporuka:

- Display: Georgia ili kvalitetniji ćirilični serif samo za H1/H2 i karakterne momente;
- UI/Body: jedan sans-serif stack za tekst, forme, dugmad i podatke;
- definisati 7 tipografskih tokena, bez lokalnih `clamp()` improvizacija;
- mobilni H1 ograničiti na 44–52 px i najviše tri reda.

#### 12. Radijusi i geometrija komponenti nisu sistem

U CSS-u se koriste radijusi od 3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 24, 25 i 28 px, plus `999px`. Slične kartice zbog toga imaju različit karakter.

Preporuka: zadržati samo:

- `radius-sm: 8px` — chip/mini kontrola;
- `radius-md: 12px` — input i dugme;
- `radius-lg: 20px` — kartica;
- `radius-xl: 28px` — modal/hero panel;
- `radius-pill: 999px` — samo statusi.

#### 13. Dekorativne hero pločice na sadržajnim stranicama nemaju značenje

`Р`, `Б`, `Љ` i `И` izgledaju kao da kodiraju kategoriju, ali odnos nije jasan. Pločice zauzimaju mnogo prostora, dok korisnik ne dobija novu informaciju.

Preporuka: ili ih povezati sa jasnim sistemom ilustracija, ili ih zameniti funkcionalnim vizualom:

- Pravila — mini dijagram prvog poteza;
- Botovi — grupni portret protivnika;
- Rečnici — poređenje širine fonda;
- Partije — pregled poslednjeg rezultata/statistike.

#### 14. Sve sadržajne stranice koriste isti masthead, ali bez zajedničkog ritma sa početnom

Masthead zauzima približno 516–611 px na desktopu. Na mobilnom naslovi idu do četiri reda, a stranica „Partije“ troši skoro ceo prvi viewport pre bilo kakve korisne akcije.

Preporuka: unutrašnje stranice treba da imaju kompaktniji header od početne:

- desktop 360–440 px;
- mobilni 280–360 px;
- ključna akcija ili korisna informacija mora ući u prvi viewport.

#### 15. Slab kontrast sekundarnog teksta i previše mikro-teksta

Veliki deo sekundarnog sadržaja koristi belu sa opacity vrednostima oko `.45–.68`, često preko gradijenata. Na početnoj postoji mnogo teksta manjeg od 12 px, posebno chipovi, meta informacije i dekorativni brojevi.

Popravka:

- telo teksta najmanje 16 px na mobilnom i 16–18 px na desktopu;
- pomoćni tekst najmanje 13–14 px;
- kontrast normalnog teksta najmanje 4.5:1;
- status/chip tekst ne sme biti jedini način prenosa važne informacije.

#### 16. Copy i lokalizacija nisu dosledni

Primeri:

- `Online`, `AI`, `auto-save`, `playtest`, `standard`, `strict`, `beta` se mešaju sa ćirilicom;
- CTA „Играј против Бака Мара“ nije gramatički ispravan;
- „Strict za meč bez rasprave“ menja pismo i ton;
- „premijum“ marketing ton i tehnički nazivi režima nisu usklađeni.

Popravka: napraviti copy glossary. Brend može zadržati `AI` i nazive režima, ali opis i CTA moraju biti gramatički i terminološki dosledni.

#### 17. Sadržajne stranice nemaju završnu globalnu navigaciju/footer

Početna ima footer, dok `/pravila`, `/botovi`, `/recnici` i `/partije` završavaju lokalnim CTA blokom. Korisnik na dnu nema pregled ostalih destinacija, informacije o proizvodu ili brz povratak.

Popravka: isti kompaktan globalni footer na svim javnim rutama.

## Audit po stranici

### Početna `/`

Dobro:

- najjasniji identitet celog proizvoda;
- serif + zlatna paleta daju prepoznatljiv srpski/editorial karakter;
- tri načina igre su razumljiva;
- orbitalne pločice imaju dobar brend potencijal.

Problemi:

- mobilna stranica je ekstremno dugačka;
- iste akcije i poruke se ponavljaju u više sekcija;
- AI kartice zauzimaju oko 3.7 mobilna viewporta;
- previše malih labela i chipova;
- dekorativne pločice se čitaju screen readerom;
- početna ima drugačiji sistem tipografije i kartica od ostatka sajta.

Predlog: početnu tretirati kao izvor novog dizajn sistema, ali smanjiti broj sekcija i prebaciti detalje na pojedinačne stranice.

### Izbor igre `/igraj`

Dobro:

- tri režima imaju jasne opise;
- preporučeni AI režim je dobro istaknut;
- desktop bento raspored je vizuelno najuspešniji deo sajta.

Problemi:

- ruta samo skroluje duboko u početnu; korisnik nema osećaj nove stranice niti jasan back state;
- H2 završava na samoj gornjoj ivici viewporta;
- setup koji sledi je previše gust;
- korak „protivnik“ je već izabran, ali wizard i dalje prikazuje tri koraka bez jasne mogućnosti povratka između njih.

Predlog: `/igraj` pretvoriti u kratku samostalnu rutu ili sheet, sa trajnim izborom režima i progresivnim otkrivanjem podešavanja.

### Pravila `/pravila`

Dobro:

- premijum polja imaju vizuelno objašnjenje;
- osnovni tok je podeljen na razumljive korake.

Problemi:

- stranica nema sadržajnu navigaciju;
- nedostaju jasna pravila za validnu reč, blank pločicu, ukrštanje, kraj partije i završni obračun;
- mobilni tok je oko 3300 px;
- tri kartice po sekciji postaju dugačak niz kartica bez promene ritma.

Predlog: kratki „Prva partija“ vodič + accordion detaljnih pravila + mini primer table.

### Botovi `/botovi`

Dobro:

- portreti daju ličnost proizvodu;
- nivoi i stilovi su razumljivi.

Problemi:

- iste bot kartice postoje i na početnoj i na ovoj stranici;
- svaka kartica ponavlja nivo, tagline, opis i stil sa sličnim značenjem;
- CTA tekstovi nisu gramatički prilagođeni imenima;
- mobilna stranica je oko 3500 px, gotovo koliko i početna na desktopu;
- uvodni strip „lako/srednje/teško+“ ponavlja informacije iz kartica.

Predlog: uporedna matrica 4 bota, jedan red po botu na mobilnom, sa jasnim atributima „tempo / reči / taktika / za koga“.

### Rečnici `/recnici`

Dobro:

- izbor rečnika je transparentan;
- postoji preporuka za ozbiljniju igru.

Problemi:

- nazivi režima i opisi mešaju ćirilicu, latinicu i engleski;
- broj reči deluje kontraintuitivno: stroži režimi prikazuju veći fond od „Pravog“;
- korisnik ne vidi konkretne primere „prihvata / ne prihvata“;
- „Za kuću / za svaki dan / za takmičenje“ i kartice ispod dupliraju objašnjenje;
- dekorativna `Љ` pločica ne objašnjava rečnik.

Predlog: tabela poređenja sa kolonama „veličina“, „imena/toponimi“, „review reči“, „preporučena upotreba“ i primerima.

### Partije `/partije`

Dobro:

- tri kategorije su jasno imenovane;
- lokalni profil bez naloga je dobar proizvodni benefit.

Problemi:

- stranica je uglavnom uvod u modal koji ponavlja iste tri kategorije;
- naslov na mobilnom zauzima četiri reda i gura funkcionalnost ispod prevoja;
- profil je modal iako je sadržaj dovoljno važan za punu stranicu;
- nema inline prikaza poslednje/aktivne partije.

Predlog: tabovi i sadržaj profila direktno na `/partije`; modal ukloniti sa ove rute.

### Igra `/igra`

Problemi:

- P0 blank state pri direktnom ulasku/refreshu;
- primarne akcije ispod desktop prevoja;
- desni panel je previsok i ne daje korisnu vrednost kada nije renderovan;
- pomoćna `?` dugmad udvostručuju broj fokusabilnih kontrola;
- sva četiri poteza izgledaju kao slične kontrole iako nemaju isti prioritet;
- na mobilnom je tabla oko 308 px, što daje ćelije oko 20 px — premalo za precizan drag/tap bez dodatne pomoći.

Predlog:

- desktop: tabla + score/timeline panel + sticky rack/action dock u jednom viewportu;
- mobilni: tabla pune širine, zatim sticky rack, jedna primarna akcija i overflow meni za zamenu/preskok;
- pomoć prikazivati kao tooltip na desktopu i info sheet na mobilnom, ne kao zasebno `?` dugme uz svaku akciju;
- uvek prikazati „na potezu“, trenutni rezultat, broj pločica u kesi i poslednji potez iznad table.

### 404

Trenutno nije deo vizuelnog proizvoda. Potrebna je brendirana stranica sa povratkom na početnu i pokretanjem nove partije.

## Predloženi jedinstveni dizajn sistem

### Dizajn pravac

Zadržati najbolje iz trenutne početne: tamna šuma, papir/ivory, zlatna pločica i kvalitetna ćirilična serifna tipografija. Ostatak proizvoda treba da postane mirniji i funkcionalniji, ne da svaka stranica pokušava da bude novi landing page.

Radni princip:

> Editorial brend spolja, precizan game UI iznutra.

### Osnovni tokeni

Boje:

- `forest-950` — globalna tamna pozadina;
- `forest-800` — panel/header;
- `paper-50` — svetle površine;
- `paper-200` — granice i sekundarne površine;
- `gold-500` — primarna akcija i akcent;
- `green-500` — uspeh/validan potez;
- `red-500` — destruktivno/nevalidno;
- `ink-900`, `ink-600`, `white-100`, `white-70` — tekst.

Tipografija:

- `display-xl`, `display-lg`, `display-md` — serif;
- `heading-lg`, `heading-md` — UI sans bold;
- `body-lg`, `body-md`, `body-sm` — UI sans;
- `label` — uppercase samo za kratke kategorije;
- minimalna veličina čitljivog teksta 13 px.

Prostor: skala `4, 8, 12, 16, 24, 32, 48, 64, 96`.

Komponente:

- Header / Mobile nav;
- Button: primary, secondary, ghost, danger, icon;
- Card: default, interactive, selected;
- Field / Radio card / Segmented control;
- Chip / Status;
- Page masthead;
- Modal / Mobile sheet;
- Tabs;
- Toast / Empty state / Loading state;
- Game action dock.

### Pravila hijerarhije akcija

- jedna primarna akcija po viewportu ili modalu;
- sekundarne akcije vizuelno tiše;
- destruktivna akcija nikada uz primarnu bez razmaka ili potvrde;
- navigacija je link, promena stanja je dugme;
- disabled stanje mora zadržati čitljiv label i objasniti razlog kada je potrebno.

## Predložena informaciona arhitektura

Desktop header:

1. Logo;
2. Igraj;
3. Botovi;
4. Pravila;
5. Rečnici;
6. Moje partije.

U aktivnoj igri header treba da pređe u game chrome:

1. Logo/back;
2. rezultat i potez;
3. rečnik;
4. zvuk;
5. meni partije.

Ne mešati marketing navigaciju i kontrole aktivne igre u isti red.

Mobilni meni mora sadržati sve javne destinacije i jasno odvojenu primarnu akciju „Igraj“.

## Plan implementacije

### Faza 0 — stabilizacija, 1–2 dana

- popraviti mobile nav stacking i interakciju;
- popraviti direktno renderovanje `/igra`;
- popraviti server fallback/404;
- ukloniti horizontalni overflow setup modala;
- dodati regresione testove za ove četiri tačke.

### Faza 1 — dizajn sistem, 2–4 dana

- napraviti jedinstvene tokene;
- napraviti osnovne button/card/form/modal komponente;
- definisati tipografsku skalu i grid;
- prestati sa dodavanjem pravila u treći/četvrti override sloj;
- postepeno izdvojiti legacy gameplay CSS u komponente.

### Faza 2 — shell i navigacija, 2–3 dana

- jedan responsive javni header;
- jedan game header;
- ispravan mobilni overlay meni;
- globalni footer;
- link semantika i aktivna stanja ruta.

### Faza 3 — ključni tok igre, 3–5 dana

- novi `/igraj` flow;
- responsive setup wizard;
- board/rack/action raspored u jednom desktop viewportu;
- mobilni sticky action dock;
- loading, empty i error stanja.

### Faza 4 — javne stranice, 3–5 dana

- skratiti početnu;
- preurediti pravila u quick-start + detalje;
- botove pretvoriti u uporediv pregled;
- rečnike pretvoriti u uporednu tabelu;
- partije pretvoriti u pravu profil stranicu;
- brendirana 404 stranica.

### Faza 5 — pristupačnost i QA, 2–3 dana

- accessibility tree bez dekorativnog šuma;
- keyboard navigacija i focus trap;
- WCAG AA kontrast;
- reduced motion;
- 320, 360, 390, 768, 1024, 1440 i 1920 px vizuelni testovi;
- testiranje sa 200% zoomom i većim sistemskim fontom.

## Tehnička preporuka za CSS arhitekturu

Ne dodavati još jedan „final-polish.css“.

Predlog strukture:

```text
web/css/
  tokens.css
  reset.css
  typography.css
  layout.css
  components/
    buttons.css
    cards.css
    forms.css
    header.css
    modal.css
    tabs.css
  pages/
    home.css
    content.css
    setup.css
    game.css
```

Tok migracije:

1. tokeni moraju biti jedini izvor boja, radijusa i senki;
2. shared komponente ne smeju biti redefinisane u page CSS-u;
3. page CSS sme menjati raspored, ne osnovni izgled dugmeta/inputa;
4. uklanjati legacy pravila čim je komponenta migrirana;
5. na kraju smanjiti ili ugasiti `landing-v3.css` i `production.css` kao override slojeve.

## Završni kriterijumi prihvatanja

- nema horizontalnog skrola na 320–1920 px;
- mobilni meni je uvek iznad sadržaja i sve stavke su dostupne;
- aktivna igra preživljava refresh bez praznog prikaza;
- desktop tabla, rack i primarne akcije staju u jedan viewport na 1366 × 768 i većim ekranima;
- setup nema više od tri jasna koraka i primarna akcija je stalno dostupna;
- nijedna javna ruta ne vraća sirov JSON korisniku;
- isti button, card, input, modal i header sistem koristi se na svim stranicama;
- dekorativni elementi nisu u accessibility tree-u;
- sav normalan tekst prolazi WCAG AA kontrast;
- javna navigacija koristi prave linkove;
- ćirilica, nazivi režima i CTA copy prate jedan glossary;
- početna na mobilnom je kraća, bez dupliranja bot/rečnik sadržaja;
- svaki ekran ima jedno jasno primarno sledeće dejstvo.

## Preporučeni redosled rada

Najveći efekat neće doći iz još jednog kruga senki i radijusa. Redosled mora biti:

1. popraviti blokirajuće interakcije i game render;
2. zaključati tokene i shared komponente;
3. srediti navigaciju i setup;
4. prilagoditi gameplay jednom viewportu;
5. tek onda vizuelno preurediti pojedinačne stranice.

Time se izbegava da se trenutni „Frankenštajn“ samo lepše našminka, a zadržava se najbolji deo postojećeg rada: prepoznatljiv tamno-zlatni identitet i ideja srpske igre reči kao premium, karakterne igre.
