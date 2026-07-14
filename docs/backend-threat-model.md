# RečMeč backend threat model

Datum: 2026-07-14
Opseg: `src/web_server.py`, `src/turso_http.py`, game/AI runtime, lokalni SQLite/Turso persistence i Render konfiguracija.

## Sistem i granice poverenja

```mermaid
flowchart LR
  U["Nepouzdan browser / HTTP klijent"] --> H["Render proxy + Handler"]
  H --> HS["Globalni HOTSEAT state"]
  H --> OS["OnlineStore"]
  HS --> G["Game + deterministic rules"]
  OS --> G
  G --> L["Read-only lexicon SQLite"]
  G --> AI["Lokalni AI search"]
  OS -->|"lokalni razvoj"| S["SQLite fajl"]
  OS -->|"produkcija, HTTPS + bearer secret"| T["Turso"]
  R["Render env/secrets"] --> H
  R --> T
```

Granice poverenja su: javni HTTP ulaz, capability token u invite URL-u, creator/admin secret, procesna memorija, lokalni filesystem i eksterni Turso servis. Nema OpenAI niti drugog runtime LLM provajdera.

## Imovina i akteri

- Imovina: privatni stalci, potezi i game snapshot-i; player invite tokeni; creator/admin ključ; Turso bearer token; player istorija i statistika; prijave reči; integritet pravila, bodovanja i leksikona.
- Akteri: anonimni posetilac, igrač sa jednim invite tokenom, beta administrator sa creator ključem, Render operator i Turso operator.
- Pretpostavka: invite token je bearer capability. Ko ga poseduje može da nastupa kao taj igrač.

## Pretnje i kontrole

| ID | Pretnja | Dokaz / putanja | Posledica | Postojeća ili uvedena kontrola | Rezidualni rizik |
|---|---|---|---|---|---|
| TM-01 | Krađa ili curenje invite tokena | Token je u query string-u `/igra?game=...&token=...`; generiše ga `OnlineStore.create_game` i vraća `_online_links` | Preuzimanje identiteta igrača | 144-bitni `token_urlsafe(18)`, `Referrer-Policy: no-referrer`, query se ne loguje u novom exception logu | Browser istorija, screenshot, clipboard, proxy/access log i dalje mogu otkriti token |
| TM-02 | Host-header poisoning invite linka | Ranije je `_base_url` direktno koristio `Host`; baseline je vratio `https://attacker.example/...` | Phishing i deljenje lažnog origin-a | Produkcija sada preferira `RECMEC_PUBLIC_BASE_URL` ili Render-ov `RENDER_EXTERNAL_URL`; regression test pokriva napadački Host | Self-hosted deployment bez kanonskog URL-a i dalje koristi validirani proto + Host fallback |
| TM-03 | Oversized/deep JSON DoS | `_body` je ranije čitao proizvoljan `Content-Length` | Memorijski i CPU pritisak, zauzimanje niti | Limit 64 KiB, 413 pre parsiranja, malformed/deep JSON recovery | Nema rate limita ni ukupnog concurrency limita |
| TM-04 | Unbounded thread exhaustion | `ThreadingHTTPServer` pravi nit po konekciji | Iscrpljenje memorije/CPU na javnom endpointu | Limit tela smanjuje cenu jednog zahteva | Potrebni bounded production server, proxy limits i rate limiting |
| TM-05 | IDOR nad player istorijom | `POST /api/player/history` prihvata samo klijentski `playerId` | Čitanje tuđe istorije ako je ID poznat/pogodiv | Povratni payload ne sadrži invite tokene | Nema autentikacije/ownership dokaza; High rizik |
| TM-06 | Javni globalni hot-seat state | `/api/new-game`, `/api/state` i lokalne akcije nemaju sesiju; `HOTSEAT` je singleton | Drugi posetilac može resetovati ili čitati javno hostovanu lokalnu partiju | Namenjeno lokalnoj igri | Na javnom Render servisu treba onemogućiti ili sesionizovati hot-seat rute |
| TM-07 | Lost update / delimičan Turso write | Svaki `TursoConnection.execute` je poseban `/v2/pipeline` poziv, `commit()` je no-op | Event, snapshot i statistika mogu se razići pri parcijalnom mrežnom kvaru | 10 s timeout, 503 user-safe odgovor, procesni lock | Nema transakcije preko više izjava ni optimistic revision uslova; High rizik |
| TM-08 | SQL injection | Svi runtime upiti koriste `?` parametre; SQL tekst nije formiran iz korisničkih vrednosti | Krađa/izmena podataka | Parametrizovani SQLite/Turso upiti | Nizak rezidualni rizik |
| TM-09 | Secret disclosure kroz greške | Generički POST catch je vraćao `str(err)`; GET nije imao globalni recovery | Interni detalji u response-u ili resetovana konekcija | Safe 500 sa request ID-em; detalj ostaje samo u server logu; Python banner uklonjen | Log pristup mora ostati ograničen operatorima |
| TM-10 | Brute force/spam | Health/config/report/player endpoints su javni; word report cap je 5.000 | Trošak niti/Turso saobraćaja i punjenje report tabele | Cap za reports, input normalizacija | Nema per-IP/per-token throttlinga |
| TM-11 | Clickjacking/MIME/referrer abuse | Baseline nije imao security headere | UI overlay napadi i nepotrebno curenje referrer-a | `X-Frame-Options: DENY`, CSP `frame-ancestors`, `nosniff`, no-referrer, Permissions-Policy | CSP još nije potpuna script/style politika |
| TM-12 | AI generiše nelegalan potez | AI bira potez iz lokalnog search-a | Korupcija stanja/bodovanja | Svaki kandidat i odabrani potez prolaze isti `validate_and_score` / `Game.play_move` kao čovek | Heuristički kvalitet može varirati, ali AI nije validation oracle |

## Najvažniji abuse scenariji

1. Napadač šalje mnogo sporih konekcija ili JSON tela: 64 KiB cap pomaže, ali unbounded thread model i odsustvo rate limita ostaju glavni DoS rizik.
2. Napadač pogađa ili dobija lokalni `playerId`: može čitati istoriju bez tokena. Rešenje zahteva pravi account/session ili potpisanu capability vezu, ne kozmetički filter.
3. Jedan online potez uspe u Turso event insert-u, a snapshot update padne: retry može duplirati event ili ostaviti nekonzistentno stanje. Potrebna je jedna transakciona pipeline operacija sa revision guard-om.
4. Javni korisnik pozove hot-seat `/api/new-game`: resetuje singleton igru svima na instanci. Public deployment mora eksplicitno razdvojiti lokalni i online režim.

## Prioriteti

1. Uvesti autentikovan ownership za istoriju/profil i odvojiti javni online API od singleton hot-seat API-ja.
2. Zameniti `ThreadingHTTPServer` bounded production serverom i dodati rate/proxy limite.
3. Grupisati Turso writes u atomsku transakciju sa optimistic concurrency kontrolom.
4. Rotirati/revokovati player capability tokene i izbaciti ih iz URL-a posle bootstrap-a kada proizvod dobije sesije.
5. Uvesti centralne redacted access logove, metrike i alerting bez tokena ili player ID labela.

## Neprovereno

- Nije izveden destruktivan exploit niti brute-force test.
- Turso i Render nisu napadani niti load-testirani uživo.
- Nisu pregledani Render dashboard ACL, secret rotation politika, access log retention ni Turso organizacioni ACL.
