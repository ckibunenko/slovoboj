# РЕЧМЕЧ — kompletan UI/UX audit

Datum audita: 14. jul 2026.  
Auditovana grana: `eksperimenti-sa-codex-ui-prototip`  
Opseg: postojeći proizvod i frontend implementacija; bez redizajna i bez izmena aplikacionog koda.

## 1. Executive summary

РЕЧМЕЧ već izgleda kao proizvod sa stavom, ne kao generičan hobi projekat. Najjači deo je prepoznatljiva kombinacija ćirilične editorial tipografije, duboke šumsko-zelene palete, drvenih pločica i karakterizovanih AI protivnika. Landing, setup modal, tabla, feedback za nelegalan potez, handover i završni rezultat vizuelno deluju promišljeno i u velikom delu premium.

Ipak, proizvod još nije spreman za zahtevne realne korisnike. Glavni problem nije dekoracija nego osnovna upotrebljivost i pristupačnost radne površine: svih 225 polja table i svih sedam pločica na stalku su klikabilni `div` elementi bez semantičke uloge, pristupačnog imena ili tastaturnog fokusa. Igra je zato praktično neupotrebljiva za korisnika koji ne koristi pokazivač i nerazumljiva čitaču ekrana. Drugi ozbiljan problem je tablet gameplay: na 1024×768 pri `scrollY=0` tabla počinje na `y=-157.5`, pa joj je gornji deo odsečen. Na 320 px tabla staje u širinu, ali su polja približno 18,8×18,8 px, što je daleko ispod pouzdane dodirne mete.

Modalni dijalozi imaju dobar vizuelni tretman i početni fokus, ali nemaju fokus trap niti inertnu pozadinu. Test tastaturom je pokazao da Tab napušta modal i prelazi na globalni brend i navigaciju ispod overlay-a. Toast poruke nemaju `role=status`, `role=alert` ni `aria-live`, pa ključna potvrda ili greška može ostati neizgovorena.

Konačna procena:

- ukupni UI: **74/100**;
- ukupni UX: **70/100**;
- pristupačnost: **42/100**;
- premium kvalitet proizvoda: **71/100**.

Preporuka nije vizuelni reset. Najveći napredak daje pravac **„taktički klub reči”**: zadržati postojeći identitet i fizičnost pločica, ali prvo napraviti robustan, semantički i responsivni gameplay workspace; zatim konsolidovati tri CSS sloja u jedan dizajn sistem i smanjiti broj dekorativnih kontejnera tamo gde sadržaj može da živi kao čist raspored.

## 2. Product and technical context

### Proizvod

РЕЧМЕЧ je srpska igra reči na ćirilici sa tri glavna načina igre:

1. protiv jednog od četiri AI protivnika;
2. online preko privatnih invite linkova;
3. lokalno za dvoje na istom uređaju, uz handover zaštitu stalka.

Ne postoje nalozi, klasična autentifikacija, billing, administrativni dashboard, podešavanja naloga, globalna pretraga niti kompleksne data tabele. „Moje partije” je lokalni profil koji povezuje aktivne online partije, istoriju i rekorde.

### Tehnička mapa

| Oblast | Zatečeno stanje |
| --- | --- |
| Backend/framework | Python stdlib `ThreadingHTTPServer`; nema web frameworka |
| Frontend | Vanilla HTML, CSS i JavaScript; nema bundlera ni frontend frameworka |
| Entry point | `src/web_server.py` → `web/index.html` → `web/app.js` |
| Routing | Client-side History API u `web/app.js`; server vraća SPA shell i korektan 404 status |
| Javne rute | `/`, `/igraj`, `/botovi`, `/pravila`, `/partije`, `/igra`; nepoznata ruta daje SPA 404 |
| Stilovi | `web/style.css` (1.918 linija), `web/landing-v3.css` (441), `web/production.css` (904) |
| Komponentna biblioteka | Ne postoji; komponente su HTML blokovi i JS string-template rendereri |
| Dizajn tokeni | Parcijalni tokeni u sva tri CSS fajla: osnovni, `--v3-*` i `--brand-*` namespace |
| Tipografija | System sans za UI; Georgia/Times za display ćirilične naslove; bez mrežnih fontova |
| Ikone | Mešavina inline outline SVG-a, Unicode strelica/simbola i emoji oznaka |
| Slike | Lokalni PNG/WebP portreti botova; WebP varijante ukupno oko 175 KB |
| Responsive | Breakpointi na 520/560/700/900/980/1080/1100/1320 px u tri CSS sloja |
| Accessibility tooling | Nema Axe/Lighthouse konfiguracije niti a11y testova u repozitorijumu |
| Browser automation | Nema commitovanog Playwright/Cypress paketa ili e2e suite-a |
| Testovi | Python `unittest`; 259 testova prolazi, uključujući HTTP i statičke landing guardrail testove |
| Persistence | Lokalni JSON/SQLite; online lokalni SQLite ili Turso; browser `localStorage` za poznate online partije |

Relevantni izvori: `README.md`, `docs/hotseat-ui.md`, `web/index.html`, `web/app.js`, `web/style.css`, `web/landing-v3.css`, `web/production.css`, `src/web_server.py`, `tests/test_web_landing.py`, `tests/test_web_server.py`.

### Komande potvrđene iz repozitorijuma

| Aktivnost | Komanda / stanje |
| --- | --- |
| Instalacija | Nije potrebna; aplikacija koristi Python standardnu biblioteku |
| Lokalni start | `python3 src/web_server.py` ili `python3 src/web_server.py --port 8808` |
| Testovi | `python3 -m unittest discover tests` |
| Build | Ne postoji build korak; statički fajlovi se služe direktno |
| Lint | Nema dokumentovane lint komande ni konfiguracije |
| Browser/e2e | Nema projektne komande; za audit je korišćen izolovan headless Chromium/Playwright |

## 3. Audit methodology

Audit je kombinovao četiri izvora dokaza:

1. pregled strukture, dokumentacije, ruta, CSS-a, JS renderera, server API-ja i testova;
2. real-browser pregled u izolovanoj lokalnoj instanci, da se ne menja postojeći save;
3. automatsko merenje overflowa, dimenzija, landmarka, naslova, targeta, fokusa i DOM semantike;
4. ručni vizuelni pregled screenshotova i praktičan keyboard walkthrough.

Pregledane viewport kategorije:

- large desktop: 1440×1000;
- standard laptop: 1280×800;
- tablet: 1024×768;
- modern mobile: 390×844;
- narrow mobile: 320×568.

Automatski pregled obuhvatio je 30 kombinacija ruta i viewporta, 17 osnovnih UI stanja i 10 dodatnih ciljnih tokova/stanja. Sačuvani sirovi nalazi su u [`audit-observations.json`](ui-ux-audit-assets/audit-observations.json), [`targeted-observations.json`](ui-ux-audit-assets/targeted-observations.json) i [`deep-check-observations.json`](ui-ux-audit-assets/deep-check-observations.json).

Automatizovana a11y provera bila je custom DOM/keyboard provera, ne Axe. Axe nije deo repozitorijuma. Ručna provera je zato bila obavezna i uključila je tab redosled, fokus, modale, touch targete, semantičku strukturu i reduced-motion ponašanje.

Napomena o alatu: instalirana in-app browser integracija nije mogla da se inicijalizuje zbog greške kontrolera `Cannot redefine property: process`; audit je nastavljen kroz stvarni Chromium sa dostupnim Playwright runtime-om. Ovo nije nalaz o aplikaciji.

## 4. Screens and flows reviewed

### Rute i ekrani

- `/` — landing/hub, hero, trust strip, nastavak partije, izbor režima, tok u tri koraka, bot showcase, sekundarne akcije i footer;
- `/igraj` — fokusirana površina za izbor režima;
- `/botovi` — sva četiri AI profila i CTA sa preselektovanim protivnikom;
- `/pravila` — quick start, premijum polja, akcije, accordion detalji i CTA;
- `/partije` — nadimak, aktivne partije, istorija, rekordi i empty states;
- `/igra` — tabla, stalak, akcije, igrači, brojač poteza bez poena, metadata i istorija;
- nepoznata ruta — brendirana 404 stranica sa stvarnim HTTP 404 statusom.

### Tokovi i stanja

- home → AI setup → izbor „Vuk / Jak” → AI tabla;
- home → online setup → kreiranje privatne partije → dva invite linka → copy toast;
- online invite → gameplay → pokušaj brisanja → native confirm;
- home → lokalni setup → mobile koraci 1/2/3 → tabla;
- lokalni pass → potvrda → handover ekran;
- izbor blanko pločice → picker svih 30 slova;
- nelegalan prvi potez van centra → inline preview greške;
- exchange selection i cancel;
- šest pass poteza → završni rezultat sa negativnim skorom i objašnjenjem;
- profil modal: aktivne, istorija i records empty state;
- mobile navigacija otvorena/zatvorena;
- reduced-motion režim;
- focus-visible i tab redosled;
- desktop, laptop, tablet, mobile i narrow-mobile kompozicije.

Ključni screenshotovi:

- [landing desktop](ui-ux-audit-assets/home-large-desktop.png) i [landing mobile](ui-ux-audit-assets/home-mobile.png);
- [AI setup desktop](ui-ux-audit-assets/setup-ai-desktop.png) i [mobile setup korak 1](ui-ux-audit-assets/mobile-setup-step-1.png);
- [gameplay desktop](ui-ux-audit-assets/local-game-board-large-desktop.png), [tablet](ui-ux-audit-assets/game-board-tablet.png) i [narrow mobile](ui-ux-audit-assets/game-board-narrow-mobile.png);
- [online invite desktop](ui-ux-audit-assets/online-invite-success.png) i [online invite mobile](ui-ux-audit-assets/online-invite-success-mobile.png);
- [nelegalan potez](ui-ux-audit-assets/invalid-move-preview.png), [pass potvrda](ui-ux-audit-assets/pass-confirmation-dialog.png), [handover](ui-ux-audit-assets/handover-dialog.png), [blanko](ui-ux-audit-assets/blank-picker-dialog.png), [kraj partije](ui-ux-audit-assets/end-game-dialog.png).

## 5. Overall scorecard

| Kategorija | Ocena /10 | Evidence-based obrazloženje |
| --- | ---: | --- |
| Visual hierarchy | 8.2 | Hero ima jasan fokus, CTA i snažan vizuelni anchor; setup i rezultat imaju dobar redosled. Gameplay desni panel i dugi content ekrani povremeno rasipaju fokus. |
| Layout and spacing | 6.7 | Desktop ritam je uglavnom disciplinovan, ali tablet gameplay fizički seče tablu; CSS cascade proizvodi različite geometrije između bliskih širina. |
| Typography | 7.8 | Georgia + system sans daje karakter i dobru ćiriličnu čitljivost; nekoliko uppercase labela pada na 10–11 px i prenisku optičku važnost. |
| Color system | 8.2 | Forest/paper/gold sistem je koherentan i prepoznatljiv; semantic board boje su jasne. Sitni translucent tekst zahteva formalnu WCAG verifikaciju nakon konsolidacije tokena. |
| Component consistency | 7.0 | Primarne akcije, setup i sistemski modali su koherentni; native confirm, mešani SVG/Unicode/emoji i tri CSS sloja ruše sistemsku konzistentnost. |
| Navigation | 7.7 | Važne destinacije su plitke, mobile menu radi i aktivna ruta je označena; nedostaje `main` struktura, a modalni fokus može da „uđe” u navigaciju ispod overlay-a. |
| Interaction design | 6.2 | Click/drag, preview, recall, exchange, pass i handover imaju dobar feedback; osnovna tabla nema tastaturnu interakciju i modalna izolacija je neispravna. |
| Forms | 7.4 | Labeli, default vrednosti, radio izbori i mobile progression su jasni; validacija imena i required komunikacija su slabi, a online linkovi nisu vezani za imena igrača. |
| Responsive design | 5.8 | Nema horizontalnog overflowa u 30 provera i mobile setup je dobar; tablet tabla je odsečena, a 320 px polja su približno 18,8 px. |
| Accessibility | 4.0 | Focus ring, labeli, reduced motion i deo ARIA imena su dobri; centralni gameplay, landmarki, modal containment, tab widgeti i toast najave nisu AA spremni. |
| Loading, empty, error, success | 7.4 | Inline preview greška, invite success, handover, empty profile i end state su kontekstualni; loading je uglavnom tekstualan, toast nije live region, blank picker nema izlaz. |
| Perceived performance | 8.4 | Nema framework/bundle overheada, font mrežnih zahteva ni request failure-a; slike imaju male WebP izvore. Nema skeletona, ali lokalne tranzicije deluju trenutno. |
| Trust and credibility | 7.8 | Pravila, privatni linkovi, autosave i objašnjenje negativnog skora podižu poverenje; generički native confirm i dvosmisleno deljenje linkova ga smanjuju. |
| Product personality | 8.8 | Ćirilica, pločice, forest/gold svet i portreti botova daju pamtljiv identitet bez kopiranja referentnih SaaS proizvoda. |
| Overall premium quality | 7.1 | Vizuelno je blizu premium nivoa; osnovna a11y i tablet stabilnost su prevelike rupe da bi proizvod trenutno bio production-premium. |

Zbirne ocene:

| Dimenzija | Ocena |
| --- | ---: |
| Overall UI | **74/100** |
| Overall UX | **70/100** |
| Overall accessibility | **42/100** |
| Overall premium product | **71/100** |

## 6. What already works well

1. **Identitet je jasan već u prvom viewportu.** Na `/` brend, obećanje, CTA i pločice čine jednu kompoziciju, ne zbir nepovezanih widgeta. [Dokaz](ui-ux-audit-assets/home-large-desktop.png).
2. **Ćirilična display tipografija je prepoznatljiva.** Georgia daje editorial/tabletop karakter bez dodatnog font requesta.
3. **Botovi nisu samo nivoi težine.** Baka Mara, Luka, Vuk i Sofija imaju ime, lice, ton i stil igre; ovo je najjači deo product personality-ja. [Dokaz](ui-ux-audit-assets/bots-mobile.png).
4. **Setup koristi disclosure prema širini.** Desktop pokazuje pregledno sve opcije, dok mobile vodi kroz tri jasna koraka sa sticky akcijama. [Dokaz korak 1](ui-ux-audit-assets/mobile-setup-step-1.png), [korak 2](ui-ux-audit-assets/mobile-setup-step-2.png), [korak 3](ui-ux-audit-assets/mobile-setup-step-3.png).
5. **Nelegalan potez je lokalizovan i popravljiv.** Poruka „Prvi potez mora preći preko centra” stoji neposredno ispod table, ne troši potez i ostavlja korisniku jasan sledeći korak. [Dokaz](ui-ux-audit-assets/invalid-move-preview.png).
6. **Handover rešava stvaran problem privatnosti.** Tabla i stalak se skrivaju pre predaje uređaja; tekst govori šta se dešava i CTA je nedvosmislen. [Dokaz](ui-ux-audit-assets/handover-dialog.png).
7. **Kraj partije objašnjava neočekivane negativne rezultate.** Ne prikazuje samo pobednika nego i razlog završetka i obračun. [Dokaz](ui-ux-audit-assets/end-game-dialog.png).
8. **Responsive overflow je disciplinovan.** Nije pronađen horizontalni overflow ni na jednoj od 30 route/viewport kombinacija.
9. **Focus-visible je jak i dosledan.** Test Tab navigacije na landing strani pokazao je 3 px zlatni outline na linkovima i dugmadima.
10. **Reduced-motion je delimično promišljen.** Hero orbite se gase u `prefers-reduced-motion: reduce`; ciljano merenje nije našlo aktivnu orbit animaciju u tom režimu.

## 7. Critical findings

### F-01 — Osnovni gameplay nije dostupan tastaturom ni čitaču ekrana

**Severity:** Critical · **Effort:** Large  
**Evidence:** `/igra`, `#board`, `#rack`; `web/app.js` funkcije `buildBoard()` i `renderRack()`; automatsko merenje: 225/225 vidljivih polja ima 0 tastaturno dostupnih elemenata, 0 uloga i 0 pristupačnih imena; 7/7 pločica na stalku takođe ima 0 dostupnih elemenata.  
**User impact:** korisnik tastature ne može da izabere pločicu niti odredi polje; čitač ekrana dobija samo kontejnerski label „tabla 15 sa 15”, bez koordinata, premije, sadržaja, selekcije i poslednjeg poteza. To sprečava završetak primarnog zadatka.  
**Recommendation:** modelovati tablu kao semantički grid sa roving `tabindex`-om, imenima tipa „H8, centar, prazno, 2× reč”, keyboard komandama za izbor/pomeranje/postavljanje i jasnim selected/invalid stanjem. Stalak mora biti lista dostupnih dugmadi/opcija sa slovom, poenima, pozicijom i selected stanjem. Dodati screen-reader instrukcije i automatizovane keyboard testove pre vizuelne dorade.

## 8. High-priority findings

### F-02 — Tablet gameplay odseca gornji deo table pri početnom učitavanju

**Severity:** High · **Effort:** Medium  
**Evidence:** `/igra`, 1024×768: `scrollY=0`, tabla `y=-157.5`, visina 428; 1000×800: `y=-173.5`; 1024×900: `y=-218.9`. [Screenshot 1024×768](ui-ux-audit-assets/game-board-tablet.png). Problem se poklapa sa pravilima u `web/production.css` za 901–1080 px.  
**User impact:** korisnik ne vidi prvi deo table i ne može pouzdano da koristi gornja polja; interfejs deluje pokvaren i nestabilan.  
**Recommendation:** ukloniti vertikalno centriranje/implicitno prelivanje u tablet gridu, definisati eksplicitne redove i proveriti `board-wrap` visinu. Acceptance kriterijum: pri `scrollY=0` cela tabla i legenda počinju ispod sticky headera na 901–1080 px i nema negativnog `getBoundingClientRect().y`.

### F-03 — Custom modali ne zadržavaju fokus i ne izoluju pozadinu

**Severity:** High · **Effort:** Medium  
**Evidence:** `#dlg-new`, `#dlg-rules`, `#dlg-profile`, `#dlg-action`, `#dlg-blank`, `#dlg-handover`, `#dlg-end`; praktičan Tab test. Posle `#rules-ok` fokus ide na `body`, zatim `#btn-brand-home` i header linkove. Posle `#btn-ai-start` fokus takođe izlazi na globalni header. Početni fokus postoji u `web/app.js`, ali nema focus trap/inert mehanizma.  
**User impact:** keyboard i screen-reader korisnik gubi kontekst, može aktivirati kontrole iza vizuelno zatvorenog overlay-a i teško nalazi povratak u modal.  
**Recommendation:** jedan reusable modal primitive: sačuvaj trigger, postavi početni fokus, ograniči Tab/Shift+Tab, postavi ostatak aplikacije na `inert`, podrži Escape gde je bezbedno i vrati fokus na trigger. Dodati e2e test za svaki tip modala.

### F-04 — Javne stranice nemaju vidljiv `main` landmark; `/botovi` preskače nivo naslova

**Severity:** High · **Effort:** Medium  
**Evidence:** `/`, `/igraj`, `/botovi`, `/pravila`, `/partije` i 404 imaju 0 vidljivih `<main>` elemenata u svih pet viewporta; home/content su `<section>` siblingi, dok je jedini `<main>` rezervisan za gameplay i skriven. `/botovi` prelazi sa H1 „Četiri stila. Tvoj tempo.” direktno na H3 „Baka Mara”.  
**User impact:** screen-reader navigacija po landmarkima i heading outline-u ne odražava stvarnu strukturu; brzo preskakanje do sadržaja je otežano.  
**Recommendation:** jedan aktivan `<main id="main-content">` po view-u ili dosledan `role="main"`, plus skip link. Bot listi dodati H2 naslov ili promeniti imena kartica u H2 tamo gde su direktne sekcije H1-a.

### F-05 — Narrow-mobile tabla ima preniske touch mete

**Severity:** High · **Effort:** Large  
**Evidence:** `/igra` na 320×568: tabla je 282×282 px, odnosno oko 18,8 px po polju pre gapova; kontrole i rack staju, ali precizno biranje jednog od 225 polja nije pouzdano. [Screenshot](ui-ux-audit-assets/game-board-narrow-mobile.png).  
**User impact:** greške u postavljanju, frustracija i povećan motorički zahtev, posebno za korisnike sa tremorom ili slabijim vidom.  
**Recommendation:** ne pokušavati da 15×15 grid istovremeno bude i ceo vidljiv i direktno precizno klikabilan na 320 px. Uvesti pristupačan „izaberi red/kolonu” ili fokusni zoom nakon izbora pločice, uz pan/zoom koji ne skriva kontekst. Desktop tabla može ostati fizički velika i stabilna; mobile treba namensku interakciju, ne samo skaliranje.

### F-06 — Toast greške i potvrde nisu najavljene asistivnoj tehnologiji

**Severity:** High · **Effort:** Small  
**Evidence:** `web/index.html` ima samo `<div id="toast" hidden>`; `toast()` u `web/app.js` menja tekst/vidljivost, ali nema `role`, `aria-live` ni `aria-atomic`. Toast se koristi za kopiranje linka, zabranu poteza, polling greške i API neuspehe.  
**User impact:** korisnik čitača ekrana ne dobija potvrdu ili razlog neuspeha, pa ne zna da li je akcija uspela i šta da uradi.  
**Recommendation:** razdvojiti status i error live region (`role=status`/`polite`, `role=alert`/`assertive`), zadržati poruku dovoljno dugo, ne oslanjati se samo na boju i ikonu i omogućiti programatsku vezu sa akcijom koja ju je izazvala.

### F-07 — Blanko picker nema Cancel/Escape putanju

**Severity:** High · **Effort:** Small  
**Evidence:** `#dlg-blank` ima 30 dugmadi slova, ali nema close/cancel kontrolu; `openBlankPicker()` nema Escape/backdrop handler. [Screenshot](ui-ux-audit-assets/blank-picker-dialog.png).  
**User impact:** slučajan izbor blanko pločice zaključava korisnika u obavezan izbor slova; oporavak je „izaberi bilo šta pa vrati pločicu”, što nije vidljivo ni prirodno.  
**Recommendation:** dodati „Odustani” i Escape koji vraćaju blanko na stalak, resetuju `pendingBlankCell` i vraćaju fokus na blanko pločicu.

### F-08 — Online invite linkovi nisu označeni imenima igrača

**Severity:** High · **Effort:** Small  
**Evidence:** nakon unosa „Ana” i „Bojan”, success panel prikazuje „IGRAČ 1” i „IGRAČ 2” sa dva privatna token linka. [Desktop](ui-ux-audit-assets/online-invite-success.png), [mobile](ui-ux-audit-assets/online-invite-success-mobile.png).  
**User impact:** kreator lako šalje pogrešan privatni link osobi; to stvara konfuziju identiteta i može da otkrije tuđi player token.  
**Recommendation:** „Ana — tvoj link” i „Bojan — pošalji ovaj link”, uz različite action copy-je, opcioni native Share na mobile i kratko upozorenje da je link privatan.

## 9. Medium-priority findings

### F-09 — Online delete koristi browser native confirm

**Severity:** Medium · **Effort:** Small  
**Evidence:** `deleteOnlineGame()` poziva `confirm(...)`, dok pass, exchange i informativne akcije koriste brendirani `#dlg-action`.  
**User impact:** nekonzistentan izgled i fokus ponašanje u najrizičnijoj akciji; proizvod na trenutak deluje manje kontrolisano i manje premium.  
**Recommendation:** koristiti isti modal primitive sa jasnim nazivom partije, posledicom, „Odustani” kao default fokusom i eksplicitnim destructive stilom.

### F-10 — Dizajn sistem je fragmentisan kroz tri CSS sloja

**Severity:** Medium · **Effort:** Large  
**Evidence:** 3.263 CSS linije; osnovni `:root`, `--v3-*` i `--brand-*`; isti selektori i breakpointi se redefinišu u `style.css`, `landing-v3.css` i `production.css`. Postoji najmanje deset breakpoint vrednosti/varijanti. Tablet regresija je konkretan simptom ovakvog cascade-a.  
**User impact:** vizuelne regresije nastaju pri lokalnoj promeni; isti component može imati različit radius/spacing/height po ruti bez jasne namere.  
**Recommendation:** inventar tokena, jedna semantička paleta i spacing skala, jedan breakpoint ugovor, zatim component layer i page layer. Migrirati po površinama uz screenshot regression testove.

### F-11 — UI rendereri otežavaju održavanje konzistentnosti

**Severity:** Medium · **Effort:** Medium  
**Evidence:** `web/app.js` ima 2.404 linije; `contentMarkup()` sadrži cele stranice u dugačkim HTML stringovima, dok se botovi, profil i modalni sadržaj renderuju različitim ručnim obrascima.  
**User impact:** ekvivalentne komponente lakše dobijaju različitu semantiku, copy i stanje; accessibility popravke moraju da se ponavljaju.  
**Recommendation:** bez promene frameworka izdvojiti male DOM/template primitive: `PageMasthead`, `Button`, `Modal`, `Tabs`, `EmptyState`, `BotCard`, `LiveRegion`, `GameAction`.

### F-12 — Ikonografija nema jedan vizuelni i semantički sistem

**Severity:** Medium · **Effort:** Medium  
**Evidence:** header/action kontrole koriste inline outline SVG, režimi koriste `AI`, `↗`, `2`, handover `↔`, rezultat `★`, a AI state emoji avatar.  
**User impact:** različite težine i baseline-i daju povremeno „assembled” osećaj; značenje dekorativnog i funkcionalnog simbola nije uvek dosledno.  
**Recommendation:** mala lokalna biblioteka outline ikona iste debljine; tekstualne oznake i brand tiles zadržati samo gde su deo identiteta. Dekorativne ikone `aria-hidden`; funkcionalne dobijaju ime preko dugmeta.

### F-13 — Sitni uppercase i muted tekst padaju ispod premium čitljivosti

**Severity:** Medium · **Effort:** Small  
**Evidence:** landing facts oko 10,4 px, footer copy oko 11,2 px, brojni kicker/meta labeli 0.58–0.75 rem; često sa opacity 0.42–0.68.  
**User impact:** tekst postoji, ali se optički gubi na mobilnom i pri slabijem vidu; „premium” počinje da deluje kao dekorativno sitan print.  
**Recommendation:** minimum 12 px samo za neesencijalni metadata, 13–14 px za važan helper; ograničiti uppercase tracking i proveriti sve translucent parove formalnim contrast testom.

### F-14 — Tab komponente nisu potpuni ARIA tab widgeti

**Severity:** Medium · **Effort:** Medium  
**Evidence:** profil koristi `role=tablist` i `role=tab`, ali nema `aria-controls`, `role=tabpanel`, roving `tabindex` ni Left/Right/Home/End ponašanje.  
**User impact:** screen-reader dobija nepotpun odnos taba i panela, a keyboard korisnik mora da tabuje kroz svaki tab umesto standardne arrow navigacije.  
**Recommendation:** implementirati WAI-ARIA tabs pattern i deliti ga između modalnog i embedded profila.

### F-15 — Records empty state ponavlja šest praznih kartica

**Severity:** Medium · **Effort:** Small  
**Evidence:** `profile-dialog-records.png` prikazuje šest kartica sa istom porukom „Još nema podataka”. [Screenshot](ui-ux-audit-assets/profile-dialog-records.png).  
**User impact:** mnogo strukture bez informacije; empty state izgleda kao nedovršen dashboard i povećava vizuelnu težinu.  
**Recommendation:** jedan koherentan records empty state sa objašnjenjem kako se rekordi pune i CTA „Započni partiju”; šest rang-lista prikazati tek kada postoje podaci.

### F-16 — Loading feedback je funkcionalan, ali vizuelno osnovan

**Severity:** Medium · **Effort:** Small  
**Evidence:** profil koristi tekst „Učitavanje...”; start dugmad dobijaju disabled/`aria-busy`, ali nema lokalnog progress labela; online admin takođe menja sadržaj u tekstualni loading.  
**User impact:** na sporom Turso/Render cold-startu korisnik vidi statičan panel ili ne zna šta se tačno čeka.  
**Recommendation:** zadržati rezervisanu visinu, dodati inline progress indikator uz konkretan copy („Učitavamo aktivne partije”), sprečiti dupli submit i ponuditi retry na grešci.

## 10. Low-priority refinements

### F-17 — Footer linkovi imaju male klik zone

**Severity:** Low · **Effort:** Small  
**Evidence:** desktop/tablet/mobile merenje footer linkova daje približno 15 px visine teksta bez 44 px hit-area.  
**Recommendation:** povećati block padding/hit area bez vizuelnog uvećavanja teksta.

### F-18 — Header CTA i brand su na pojedinim širinama 42 px visoki

**Severity:** Low · **Effort:** Small  
**Evidence:** `#btn-new` i mobile `#btn-brand-home` mere 42 px; ostali primarni targeti uglavnom ispunjavaju 44–48 px.  
**Recommendation:** normalizovati minimum na 44 px, idealno 48 px za mobile.

### F-19 — Landing eager-loaduje sve četiri slike botova ispod folda

**Severity:** Low · **Effort:** Small  
**Evidence:** `botPortrait()` postavlja `loading="eager"` i za `size="main"`; landing renderuje četiri WebP portreta, ukupno oko 175 KB.  
**Recommendation:** prvi vidljivi portret eager/high priority, ostali `loading=lazy`; zadržati eksplicitne dimenzije radi bez CLS-a.

### F-20 — Dugi landing ima nekoliko ponovljenih obećanja

**Severity:** Low · **Effort:** Small  
**Evidence:** „bez naloga”, „brz početak” i „tri načina” pojavljuju se u hero/trust, mode i play-path sekcijama. Mobile full page je izrazito duga.  
**Recommendation:** skratiti jednu dokaznu sekciju; ne uklanjati bot showcase ni karakter proizvoda.

### F-21 — 404 je vizuelno dobar, ali nema korisne sekundarne destinacije

**Severity:** Low · **Effort:** Small  
**Evidence:** `/nepostojeca-stranica` nudi samo povratak na početnu.  
**Recommendation:** dodati direktne linkove „Igraj” i „Pravila”, uz zadržavanje jednostavne kompozicije.

## Consolidated findings table

| ID | Severity | Category | Route/Component | Finding | User impact | Recommendation | Effort |
| -- | -------- | -------- | --------------- | ------- | ----------- | -------------- | ------ |
| F-01 | Critical | Accessibility / interaction | `/igra` `#board`, `#rack` | 225 polja i 7 pločica nemaju role, name ni keyboard pristup | Primarni zadatak nije moguć bez pokazivača | Semantički grid, roving tabindex, keyboard placement i SR instrukcije | Large |
| F-02 | High | Responsive | `/igra`, 901–1080 px | Tabla počinje iznad viewporta pri `scrollY=0` | Gornji deo table nevidljiv/neupotrebljiv | Popraviti tablet grid rows i vertikalno poravnanje; dodati regression test | Medium |
| F-03 | High | Accessibility | Svi custom modali | Fokus izlazi u pozadinsku navigaciju | Gubitak konteksta i aktiviranje UI-ja ispod overlaya | Reusable focus-trapped modal + `inert` + restore focus | Medium |
| F-04 | High | Semantics / IA | Sve ne-game rute, `/botovi` | Nema vidljivog `main`; H1→H3 skok | Slaba landmark i heading navigacija | Aktivni main/skip link; korektan heading outline | Medium |
| F-05 | High | Mobile usability | `/igra` 320 px | Polja su oko 18,8 px | Visok rizik pogrešnog postavljanja | Mobile placement assist ili zoom/pan interakcija | Large |
| F-06 | High | Feedback / accessibility | `#toast` | Nema live region semantiku | Uspeh i greške mogu ostati neizgovoreni | Status/alert live regioni i dovoljno trajanje | Small |
| F-07 | High | Recovery | `#dlg-blank` | Nema Cancel/Escape | Korisnik je prisiljen da izabere slovo | Cancel/Escape + restore state/focus | Small |
| F-08 | High | Online UX / trust | Invite success | Linkovi su „Igrač 1/2”, ne Ana/Bojan | Moguć pogrešan privatni link | Labeli po imenu i jasni share actioni | Small |
| F-09 | Medium | Component consistency | Online delete | Native `confirm()` umesto product modala | Rizik i premium kvalitet deluju nekonzistentno | Brendirani destructive modal | Small |
| F-10 | Medium | Design system | 3 CSS fajla | Tri token namespace-a i preklopljeni breakpointi | Regresije i sporije održavanje | Konsolidovati tokene, breakpointe i layers | Large |
| F-11 | Medium | UI architecture | `web/app.js` | Veliki HTML string rendereri i ručne varijante | A11y/visual popravke se dupliraju | Male framework-neutral template primitive | Medium |
| F-12 | Medium | Icons | Header, modes, dialogs | SVG/Unicode/emoji nisu jedan sistem | Povremeno assembled osećaj | Jedan outline icon set + jasna semantika | Medium |
| F-13 | Medium | Typography / contrast | Kicker, facts, footer | 10–11 px translucent tekst | Slaba čitljivost na mobile/slab vid | Podići minimum i formalno testirati kontrast | Small |
| F-14 | Medium | Accessibility | Profile tabs | Nepotpun ARIA tabs pattern | Slab SR odnos i keyboard ergonomija | Tabpanel/controls/roving tabindex/arrows | Medium |
| F-15 | Medium | Empty state | Records | Šest praznih kartica ponavlja isti sadržaj | Vizuelni šum bez vrednosti | Jedan akcioni empty state | Small |
| F-16 | Medium | Perceived performance | Profile/start/admin loading | Tekstualni, generički loading | Neizvesnost na sporom backendu | Kontekstualni progress, retry i reserved layout | Small |
| F-17 | Low | Touch targets | Content footer | Linkovi imaju oko 15 px hit-height | Teže tapovanje | Nevidljivi padding do 44 px | Small |
| F-18 | Low | Touch targets | Header CTA/brand | Pojedini targeti 42 px | Blago ispod AA target minimuma | Minimum 44/48 px | Small |
| F-19 | Low | Performance | Landing bot images | Sva četiri `main` portreta su eager | Nepotreban initial transfer | Lazy-load ispod folda | Small |
| F-20 | Low | Content hierarchy | Landing | Ponavlja „bez naloga/brzo/3 načina” | Duža mobile stranica | Sažeti jednu support sekciju | Small |
| F-21 | Low | Navigation | 404 | Samo „Početna” recovery | Manje brzih izlaza | Dodati „Igraj” i „Pravila” | Small |

## 11. Page-by-page review

### `/` — landing/hub

**Šta radi dobro:** prvi viewport je brendiran, ne izgleda kao dashboard; headline, CTA i pločice imaju jasan redosled; likovi botova daju memorabilnost. [Desktop](ui-ux-audit-assets/home-large-desktop.png), [mobile](ui-ux-audit-assets/home-mobile.png).

**Problemi:** mobile stranica je veoma duga; tri vrednosne poruke se ponavljaju; sitan facts/footer tekst; nema `main` landmark. Aktivna partija je dobro vidljiva, ali continue blok dodatno produžava put do izbora novog režima.

### `/igraj`

**Šta radi dobro:** uklanja hero i vodi direktno na izbor režima; primary AI opcija i sekundarni online/local izbor imaju jasnu važnost. [Narrow mobile](ui-ux-audit-assets/play-narrow-mobile.png).

**Problemi:** tri mode površine imaju različitu visinu i tretman, što AI-u daje opravdan prioritet, ali sekundarne opcije na 320 px imaju zbijen copy. Fokus posle otvaranja setupa nije zadržan u modalu.

### `/botovi`

**Šta radi dobro:** svi botovi imaju jasnu težinu, osobinu i preporuku; portreti su kvalitetni i stilski koherentni. [Mobile](ui-ux-audit-assets/bots-mobile.png).

**Problemi:** H1→H3 struktura; četiri velike kartice čine veoma dug mobile tok; CTA tekst i kartica imaju višestruke informacije koje se mogu skratiti bez gubitka ličnosti.

### `/pravila`

**Šta radi dobro:** pravila su progresivno organizovana: tri koraka, premije, akcije, detalji. Nelegalni potez i završno bodovanje objašnjeni su pošteno. [Mobile](ui-ux-audit-assets/rules-mobile.png).

**Problemi:** stranica je duga i koristi mnogo kartica/okvira; na mobile-u je čitljiva, ali scanning zahteva mnogo skrola. Accordion default otvara dva od četiri detalja, što dodatno povećava visinu.

### `/partije`

**Šta radi dobro:** jasno kaže da je profil lokalan i bez naloga; aktivna online partija prikazuje status, skor, poslednji potez i „Nastavi”. [Aktivna partija](ui-ux-audit-assets/profile-page-active-online.png).

**Problemi:** tabs nisu kompletan ARIA widget; records empty state je šest praznih kartica; vizuelni hero je veći od operativnog sadržaja za povratničkog korisnika.

### `/igra`

**Šta radi dobro:** desktop kompozicija stavlja tablu u centar; stalak i četiri akcije su blizu; status igrača, kesa, history i scoreless streak su jasni. Preview greške je izuzetan primer kontekstualnog feedbacka.

**Problemi:** F-01, F-02 i F-05 direktno pogađaju centralni task. Na desktopu prazna istorija zauzima veliku površinu, ali ne smeta tabli. Na mobile-u side panel pada ispod folda, pa korisnik ne vidi scoreless rizik dok igra; sa druge strane, tabla/rack/akcije ostaju prioritet, što je ispravna hijerarhija.

### 404

**Šta radi dobro:** brendirana je, vraća stvarni 404 status i ne prikazuje raw server grešku.

**Problemi:** recovery je samo početna, bez direktnog puta na igru ili pravila.

## 12. Responsive review

### Large desktop — 1440×1000

- landing i gameplay imaju dobro iskorišćenu širinu;
- tabla 660×660, side panel 350 px; stalak i akcije ostaju u prvom viewportu;
- setup modal 1040×otprilike 590 deluje uravnoteženo;
- profile hero ima dosta whitespace-a, ali zadržava premium ton.

### Standard laptop — 1280×800

- gameplay tabla se spušta na 460×460 zbog `100dvh - 340px`; ostaje čitava i funkcionalna;
- side panel staje u viewport sa internim skrolom;
- sadržajne stranice i landing nemaju overflow.

### Tablet — 1024×768

- javne rute se prebacuju na mobile nav i ne overflowuju;
- gameplay ima ozbiljnu regresiju: gornji deo table je iznad viewporta pri scrollY 0;
- rack, kontrole i sažeti side grid su inače dobro zamišljeni, ali ne mogu nadoknaditi nevidljivu tablu.

### Modern mobile — 390×844

- hero i orbit sistem se slažu u jednu kolonu;
- mobile setup je dobar trokorak sa sticky navigation;
- online linkovi koriste `overflow-wrap:anywhere` i ne prave horizontalni overflow;
- gameplay tabla je oko 350 px i touch preciznost je bolja nego na 320, ali još ispod 44 px po polju;
- side info ide ispod akcija, što čuva primarni task.

### Narrow mobile — 320×568

- nema horizontalnog overflowa;
- izbor režima ostaje čitljiv;
- gameplay tabla 282 px, rack 278 px, kontrole 278×110; akcije staju u 2×2 grid;
- polja su premala za pouzdan direktan tap i sticky rack prekriva donju ivicu table za nekoliko piksela u screenshotu.

## 13. Accessibility review

### Automatizovani nalazi

- 0 horizontal overflow slučajeva u 30 ruta/viewport kombinacija;
- 0/225 polja table tastaturno dostupno; 0 role/name;
- 0/7 rack pločica tastaturno dostupno; 0 role/name;
- 0 visible `main` landmarka na svim ne-game rutama;
- H1→H3 skok na `/botovi`;
- footer hit-area približno 15 px; pojedini header targeti 42 px;
- reduced-motion gasi hero orbit animacije;
- inputi u posmatranim formama imaju visible label;
- nisu pronađeni duplirani ID-jevi ni horizontalni overflow.

### Ručno posmatrani nalazi

- visible focus je jasno vidljiv i visokog kontrasta;
- Tab izlazi iz custom modala na background UI;
- blank picker nema izlaz bez izbora slova;
- toast nije live region;
- tabovi nemaju standardnu arrow-key interakciju;
- board premium boje imaju tekstualnu legendu, pa se značenje ne prenosi samo bojom;
- portreti botova imaju smislen alt tekst; dekorativne pločice/orbite su `aria-hidden`;
- reduced-motion je prisutan, ali treba proširiti i testirati sve transition/reveal varijante nakon refaktora;
- nisu korišćeni pravi NVDA/JAWS/VoiceOver walkthrough ni switch-control uređaj, pa ostaju dodatne screen-reader i motorne provere.

### WCAG 2.2 AA procena

Trenutno stanje ne zadovoljava praktični AA standard zbog operabilnosti centralnog gameplaya, focus containmenta i target size problema. Najrelevantniji principi su Keyboard, Focus Order, Name/Role/Value, Status Messages, Bypass Blocks i Target Size (Minimum).

## 14. Design-system and component review

### Tokeni

Postoje dobri semantički začeci (`--brand-forest`, `--brand-gold`, radius i z-index slojevi), ali landing ima paralelni `--v3-*` sistem, dok gameplay i dalje koristi osnovne `--bg`, `--accent`, `--cell`, `--tw` tokene. Potrebno je razdvojiti:

- brand: forest/paper/gold/ink;
- semantic: success/warning/danger/info/focus;
- game: premium word/letter polja i tile materijal;
- surface: canvas/raised/overlay/interactive;
- typography, spacing, radius, shadow, motion i layer skale.

### Komponente

- **Buttons:** uglavnom koherentni; normalizovati 44/48 px i destructive pattern.
- **Forms:** label/radio vizuelno dobri; dodati required/error API i standardizovati helper tekst.
- **Cards/surfaces:** landing i rules prečesto koriste zaobljene kutije; kartice zadržati za mode, bot i stvarne record entitete, a proceduralni sadržaj prebaciti na liste/dividere.
- **Tabs:** vizuelno jasni, semantički nepotpuni.
- **Modals:** vizuelno najjača komponenta, ali funkcionalno moraju postati jedan primitive.
- **Toast:** pozicija i fit-content širina su dobri; semantika i tajming nisu.
- **Board/rack:** vizuelno snažni, ali zahtevaju novu interakcionu i semantičku osnovu.
- **Icons:** standardizovati stroke i optičke dimenzije; brend simboli mogu ostati posebni.

## 15. UX flow review

### AI flow

Broj koraka i naming su dobri: korisnik bira ličnost, ne apstraktan difficulty. Preselection sa `/botovi` radi. Primarno poboljšanje je accessibility setupa i table, ne skraćivanje flowa.

### Local hot-seat flow

Setup, pass potvrda i handover daju visok nivo sigurnosti. Handover copy jasno govori zašto je sadržaj sakriven. Potrebno je omogućiti keyboard gameplay i razmotriti „vrati se” samo pre otkrivanja sledećeg stalka.

### Online invite flow

Kreiranje, auto-save i copy rade; mobile linkovi se prelamaju. Najveći rizik je generičko „Igrač 1/2” označavanje privatnih linkova. Native confirm za delete je nekonzistentan. Remote multi-device polling i cold-start nisu potvrđeni u ovom lokalnom auditu.

### Move flow

Select → place → live preview → confirm je dobar mentalni model. Recall je vidljiv; nelegalan potez je objašnjen u kontekstu. Blanko nema cancel. Drag/reorder funkcioniše za pointer, ali nema keyboard ekvivalent.

### Exchange/pass flow

Obe akcije imaju objašnjenje posledica. Pass potvrda eksplicitno navodi 0 poena, promenu igrača i scoreless streak. Ovo treba očuvati.

### Profile/history/records

Status aktivne partije i continue CTA su jasni. Empty history je razumljiv. Records treba jedan objedinjeni empty state; tab semantika i loading treba da budu robustniji.

## 16. Premium-quality assessment

1. **Da li proizvod trenutno deluje premium?** Vizuelno često da; kao kompletan proizvod još ne, zbog core accessibility i tablet regresije.
2. **Da li izgleda namerno ili sklopljeno?** Landing, botovi, setup i gameplay izgledaju namerno. Ikone, native confirm i CSS arhitektura otkrivaju sklopljene slojeve.
3. **Da li ima koherentan dizajn sistem?** Ima koherentan vizuelni jezik, ali ne i jednu koherentnu implementaciju dizajn sistema.
4. **Da li je vizuelna hijerarhija dovoljno jaka?** U hero/setup/result ekranima da; na dugim content stranicama i praznom records gridu slabije.
5. **Da li uliva poverenje?** Pravila, privatnost, autosave i jasne greške ulivaju poverenje; pogrešno označivi invite linkovi i native confirm ga smanjuju.
6. **Da li je memorabilan?** Da. Ćirilica, pločice i botovi su prepoznatljivi.
7. **Da li je vizuelno konkurentan kvalitetnim modernim aplikacijama?** U art directionu delimično; u responsive robustnosti, accessibility-ju i component engineeringu nije.
8. **Šta ga sprečava da danas bude premium?** Nedostupan core task, odsečena tablet tabla, neizolovani modali, fragmentisan CSS i nedovoljno robustan system feedback.
9. **Šta se ne sme izgubiti?** Forest/gold identitet, ćirilična editorial tipografija, fizičnost pločica, karakter botova, inline preview i pošteno objašnjenje pravila/rezultata.
10. **Koji jedan pravac daje najveći napredak?** „Taktički klub reči”: identitet ostaje, ali gameplay postaje prvo semantički i responsivni alat, a dekoracija služi koncentraciji.

## 17. Recommended design direction

### Naziv pravca: Taktički klub reči

**Željeni emocionalni utisak:** inteligentno, taktilno, mirno kompetitivno i domaće; više ozbiljna savremena društvena igra nego casino ili generičan SaaS.

**Vizuelni principi:**

- jedna dominantna radnja po ekranu;
- tabla je glavni radni prostor, ne samo ilustracija;
- pločice i bot portreti nose fizičnost; rutinski UI ostaje mat i tih;
- whitespace i dividers pre dodatnih kartica;
- brand gold označava akciju/pažnju, ne svaku dekoraciju.

**Density:** landing editorial i prozračan; gameplay gust ali operativan; content stranice srednje gustine sa kraćim sekcijama.

**Typography:** zadržati Georgia/Times karakter za brand i velike ćirilične naslove; system sans za radni UI; definisati 6-step skalu i minimum čitljivog helper teksta.

**Color strategy:** jedna forest/paper/gold osnova; crvena/plava/roze rezervisane za game premiums i semantička stanja. Formalizovati kontrast translucent tekstova.

**Surfaces and borders:** canvas → quiet surface → raised interactive → overlay. Ne stavljati border i radius oko svake informacione grupe; mode, bot, record i modal ostaju stvarne komponente.

**Radius:** 8 px za tile/control detalje, 12 px za kontrole i male surface-e, 20–22 px za velike modal/promo površine; 999 px samo za status pill.

**Shadows:** fizičke pločice i overlay mogu imati dubinu; rutinski paneli koriste border/tonsku razliku; ukloniti nepotrebne shadow varijante.

**Icons:** jedna outline porodica 1.75–2 px; dosledan 20/24 px box. Unicode ostaviti samo za brand/game simboliku, ne kao opšti UI set.

**Motion:** 140–220 ms za hover/focus/layout; tile placement sekvenca ostaje prepoznatljiva; modal fade/scale suptilan; reduced-motion potpuno uklanja orbite, reveal i velike transformacije.

**Navigation:** globalni header ostaje tanak; „Igraj” je jedini dominantni CTA. U gameplayu header se svodi na brand, sound, rules/profile i overflow menu; na mobile-u ne sme krasti prostor tabli.

**Responsive philosophy:** desktop zadržava veliku, stabilnu tablu; tablet prvo garantuje celu tablu ispod headera; narrow mobile dobija namensku placement assist interakciju umesto beskonačnog smanjivanja 15×15 grid-a.

**Content hierarchy:** stanje → primarna radnja → posledica → sekundarni detalji. Ponavljajuće marketinške tvrdnje skratiti; proceduralni copy ostaviti tamo gde sprečava grešku.

**Component personality:** pločice i botovi su ekspresivni; dugmad, inputi, tabovi i paneli su mirni, precizni i pouzdani.

## 18. Prioritized implementation roadmap

### Phase 1 — Foundation and urgent usability

**Ciljevi:** učiniti osnovnu igru operabilnom i stabilnom pre vizuelnog refaktora.

**Površine/komponente:** `/igra`, `#board`, `#rack`, tablet layout, svi modali, toast, blank picker, landmarks, online invite success.

**Redosled:**

1. F-02 tablet clipping sa regression testom;
2. F-01 semantički/keyboard board i rack;
3. F-03 modal primitive i inert pozadina;
4. F-06 live regions i F-07 blank cancel;
5. F-04 landmarks/headings;
6. F-08 imenovani invite linkovi;
7. F-05 mobile placement assist prototip i test.

**Očekivani uticaj:** uklanjanje task-blockera, veća pouzdanost, WCAG napredak i manji rizik od pogrešnih online linkova.  
**Dependencies:** dogovor keyboard modela table; mobile interaction prototip; e2e browser test setup.  
**Effort:** Large.

### Phase 2 — Design-system consolidation

**Ciljevi:** jedan token/component ugovor i predvidiv responsive cascade.

**Površine/komponente:** sva tri CSS fajla, buttons, inputs, tabs, modal, toast, cards/surfaces, icons, typography, motion.

**Redosled:** token inventory → semantic tokens → spacing/type/radius/shadow scales → component layer → breakpoint contract → postepena migracija ruta.

**Očekivani uticaj:** manje vizuelnih regresija, brže iteracije, veća konzistentnost.  
**Dependencies:** Phase 1 interakcioni ugovori; screenshot regression baseline.  
**Effort:** Large.

### Phase 3 — Core screen redesign

**Ciljevi:** poboljšati najvrednije površine bez gubitka identiteta.

**Površine/komponente:** gameplay workspace, `/igraj`, setup, online invite, `/partije`, `/pravila`.

**Redosled:** gameplay desktop/tablet → gameplay mobile assist → setup/invite → profile → rules/landing content reduction.

**Očekivani uticaj:** brži task completion, bolja preglednost i manji cognitive load.  
**Dependencies:** stabilni tokeni i primitive iz Phase 2.  
**Effort:** Large.

### Phase 4 — Premium polish

**Ciljevi:** mikrointerakcije, perceived performance, empty/success states i završna product personality dorada.

**Površine/komponente:** tile motion, turn transition, skeleton/progress, records empty, sharing, 404, imagery loading, reduced motion.

**Redosled:** loading/retry → empty/success → motion → icon polish → final responsive/a11y QA.

**Očekivani uticaj:** proizvod deluje stabilno, zrelo i pažljivo završen.  
**Dependencies:** prve tri faze; real-device i remote online test.  
**Effort:** Medium.

## 19. Quick wins

1. Dodati `role=status`/`role=alert`, `aria-live` i `aria-atomic` toast regionima — F-06.
2. Dodati „Odustani” i Escape u blank picker — F-07.
3. Prikazati „Ana — tvoj link” i „Bojan — pošalji ovaj link” — F-08.
4. Zameniti native online delete confirm postojećim action modal stilom — F-09.
5. Dodati aktivni `main` landmark i skip link svim javnim view-ovima — F-04.
6. Ispraviti `/botovi` H1→H3 skok — F-04.
7. Povećati footer/header hit-area na minimum 44 px — F-17/F-18.
8. Podići 10–11 px helper/meta tekst i proveriti translucent kontrast — F-13.
9. Zameniti šest praznih record kartica jednim akcijskim empty state-om — F-15.
10. Prebaciti bot portrete ispod folda na lazy loading — F-19.

## 20. Risks and dependencies

- Semantički board nije samo HTML zamena; potreban je dogovor oko keyboard mentalnog modela, koordinata i screen-reader verbosity-ja.
- Mobile target problem se ne rešava samo većim CSS targetom jer 225 polja fizički ne mogu stati na 320 px; potreban je interaction design.
- CSS konsolidacija nosi visok regression rizik bez screenshot/e2e baseline-a.
- Dinamički string rendereri zahtevaju pažljivu migraciju da se ne promeni API/game behavior.
- Remote Turso/Render cold-start, stvarni multi-device polling, turn notification zvuk i background-tab ponašanje nisu potvrđeni lokalnim auditom.
- Nema autentifikovanih/account/settings površina za audit; one trenutno nisu deo proizvoda.
- Nisu izvedeni VoiceOver/NVDA/JAWS real-device walkthrough, browser zoom 200/400%, forced-colors i high-contrast OS testovi.
- In-app browser kontroler je bio nedostupan zbog greške alata; real Chromium/Playwright je uspešno korišćen kao fallback.

## 21. Final verdict

РЕЧМЕЧ ima ono što je najteže naknadno izmisliti: autentičnu ličnost, dobar ton, jasan proizvodni koncept i nekoliko vrlo kvalitetnih UX detalja. Ne treba ga pretvarati u generičan „moderni SaaS”, niti uklanjati fizičnost pločica, ćiriličnu tipografiju ili botove.

Ali premium nije samo izgled. Dok osnovna igra ne može da se završi tastaturom, tablet prikazuje odsečenu tablu, a fokus odlazi iza modala, proizvod nije production-premium bez obzira na kvalitet art directiona. Prva implementaciona faza zato mora biti accessibility i responsive foundation, ne novi vizuelni sloj.

Ako se Phase 1 uradi disciplinovano, postojeći vizuelni identitet je dovoljno jak da proizvod brzo pređe iz „impresivnog prototipa” u kredibilan, pamtljiv i ozbiljno upotrebljiv proizvod.
