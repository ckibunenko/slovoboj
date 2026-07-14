# RečMeč backend performance, security and production audit

Datum: 2026-07-14
Status: audit završen; Phase 1 follow-up implementiran i lokalno testiran; nije izvršen deploy niti test živog Turso/Render okruženja.

## 0. Follow-up implementation — 2026-07-14

Posle prvobitnog audita implementirani su sledeći prioritetni nalazi:

- **B-05 lokalno rešen:** online `move`/`exchange`/`pass` koriste celobrojni revision, idempotency ključ i jednu atomsku `BEGIN IMMEDIATE` transakciju. Turso klijent šalje jedan Hrana batch umesto pojedinačnih write pipeline poziva. SQLite failure-injection test prolazi na svakoj statement granici; paralelni duplicate cold submission završava jednim eventom i jednim revision inkrementom.
- **B-02 lokalno rešen:** hot-seat više nije procesni singleton za sve posetioce. Svaki browser dobija zasebnu HttpOnly/SameSite session capability, zaseban snapshot i bounded LRU/TTL lifecycle (256 sesija, 24 h).
- **B-03 lokalno rešen:** player history zahteva player capability koji server izdaje samo uz važeći game token. Server čuva SHA-256 hash, ne plaintext capability; game-player binding se više ne može prepisati tuđim player ID-em.
- **B-04 lokalno rešen:** server ima bounded request concurrency (32 default, konfigurabilno), overload `503` bez stvaranja dodatne niti i bounded token-bucket rate limiting. Health ostaje izuzet za platformsku proveru.
- **B-14 delimično rešen:** dodat je Python `3.11.11` pin, a Render build mora da izvrši ceo test suite. Eksperimentalna deploy grana ostaje nepromenjena.
- **B-06 delimično rešen:** stdlib server sada ima bounded concurrency, ali Render plan ostaje `free`; prelazak na plaćeni always-on plan nije urađen bez vlasničke/billing odluke.
- **B-12 dodatno optimizovan:** `create_game` sada upisuje game i oba player reda u jednom atomskom batch-u umesto pet zasebnih Turso poziva. Normalni `move`/`exchange`/`pass` preflight spaja game row i idempotency proveru u jedan `LEFT JOIN`, pa action putanja koristi jedan read i jedan write batch umesto dva read-a i batch-a. Lokalni Turso contract test meri ove granice poziva; live RTT/p50/p95 još nije izmeren.

Lokalna verifikacija posle follow-up-a: `python3 -m unittest discover tests` → **277 testova, OK**. Turso batch wire format ima unit fixture, ali prava remote transakcija, Render Python 3.11 build, cold-start, SIGTERM pod in-flight zahtevom i rollout/rollback još nisu potvrđeni uživo.

## 1. Executive summary

Backend je mali, brz i dobro testiran za privatni beta obim, ali još nije production-grade javni servis. Lokalni validni API zahtevi su uglavnom ispod 1 ms, pravila igre imaju jedan deterministički izvor istine, Turso ima eksplicitan timeout, a 265 testa prolaze. Najveći potvrđeni runtime problem bio je paralelni cold-load AI indeksa: dve niti su gradile dva objekta i profil je dostizao 550.336 KiB peak RSS, više od Render Free limita od 512 MB. Single-flight LRU cache je spustio profilisani peak na 286.768 KiB i vraća isti objekat obema nitima.

Dva rastuća SQLite upita radila su full scan. Indeksi su smanjili p95 istorije igrača sa 0,647 na 0,080 ms i završnog bingo upita sa 2,926 na 0,009 ms na sintetičkom skupu od 10.000 partija i 120.000 događaja. Ponovljeno čitanje board JSON-a u `/api/config` je uklonjeno; p50 je pao sa 0,285 na 0,246 ms.

Nema potvrđenog memory leak-a: posle warm-up i thread/allocator rasta RSS je bio potpuno ravan kroz 2.000 uzastopnih `/api/state` zahteva. Ipak, javna produkciona spremnost je **52/100** zbog singleton hot-seat state-a bez sesije, neautentikovanog player-history identiteta, unbounded thread servera bez rate limiting-a, neatomskih višekoračnih Turso write-ova, minimalne observability infrastrukture i Render Free plana koji sama Render dokumentacija ne preporučuje za produkciju.

## 2. Detected architecture and stack

- Runtime: Python stdlib, lokalno Python 3.9.6; nema `requirements.txt`, `pyproject.toml`, ORM-a ni third-party web frameworka.
- Entrypoint: `python3 src/web_server.py`; `Procfile` i `render.yaml` koriste isti proces.
- HTTP: `BaseHTTPRequestHandler` + `ThreadingHTTPServer` (`src/web_server.py:29`, `src/web_server.py:1157`, `src/web_server.py:1431`).
- Persistence: procesni `HOTSEAT` snapshot fajl; `OnlineStore` koristi SQLite lokalno ili `TursoConnection` u produkciji (`src/web_server.py:507`).
- Leksikon: read-only SQLite od 76 MB za membership lookup; AI dodatno učitava gzip od 6,3 MB u anagram mapu od 346.772 potpisa i 499.716 kraćih oblika.
- AI: lokalni rule/search protivnik, ne LLM. `MediumAI.choose` ima 0,45–1,20 s budget i 1.200–3.600 validacija (`src/ai_player.py:346`); svaki potez prolazi `validate_and_score` (`src/ai_player.py:286`, `src/game.py:161`).
- External service: samo Turso `/v2/pipeline` preko `urllib`, sa 10 s timeout-om (`src/turso_http.py:72-112`). Nema OpenAI runtime integracije.
- Deployment: Render web service, `plan: free`, Frankfurt, eksperimentalna branch, stdlib start command i `/api/health` (`render.yaml:1-20`).
- Testovi: stdlib `unittest`, real HTTP integration testovi, AI/game/lexicon/Turso fixture testovi.

### Request and data path

```mermaid
flowchart LR
  B["Browser / API client"] --> R["Render proxy"]
  R --> H["Handler"]
  H -->|"hot-seat lock"| HS["HOTSEAT singleton + atomic JSON save"]
  H -->|"online lock"| OS["OnlineStore"]
  HS --> G["Game + game_engine"]
  OS --> G
  G --> W["Read-only lexicon SQLite"]
  G --> AI["MediumAI + bounded anagram cache"]
  OS -->|"dev"| SQ["SQLite"]
  OS -->|"Render"| TU["Turso HTTPS"]
```

Veliki in-memory resurs je AI anagram indeks. Pozadinsku inicijalizaciju pokreće `warm_ai_caches` (`src/web_server.py:1403-1430`); sada je zaštićena single-flight lock-om i LRU granicom od četiri moda (`src/ai_player.py:86-140`).

## 3. Audit scope and methodology

1. Pregledani su README, deployment dokumentacija, `render.yaml`, `Procfile`, kompletni HTTP, storage, game, validator, AI i Turso moduli i relevantni testovi.
2. Lokalni server je pokretan u izolovanom `RECMEC_LOCAL_DIR` sa creator key-em i kanonskim public URL-om.
3. Izmereni su cold health readiness, sekvencijalni p50/p90/p95/p99, TTFB, payload, offline gzip veličina, health throughput pri concurrency 16, RSS warm-up i bounded soak.
4. AI cache je posebno profilisan sa `tracemalloc` i dve istovremene cold-load niti.
5. SQLite planovi i latency su mereni na 10.000 completed games, 20.000 completed-player redova i 120.000 game events.
6. Security probe je proverio oversized JSON, response headere, server banner i Host-header invite origin.
7. Posle svake izmene ponovljeni su odgovarajući profiler/benchmark i regression testovi.

Reprodukcija:

```bash
python3 tools/backend-audit/benchmark_backend.py --output docs/backend-audit-assets/after.json
python3 tools/backend-audit/profile_ai_cache.py --threads 2 --output docs/backend-audit-assets/ai-cache-after.json
python3 tools/backend-audit/profile_database.py --output docs/backend-audit-assets/database-after.json
python3 -m unittest discover tests
```

## 4. Endpoint and flow inventory

| Method | Route | State/dependency | Authorization |
|---|---|---|---|
| GET | `/api/health` | process only | public |
| GET | `/api/config` | immutable game config | public |
| GET | `/api/state` | global hot-seat | none |
| POST | `/api/new-game`, `/api/preview`, `/api/move`, `/api/exchange`, `/api/pass` | global hot-seat + save file + game rules/AI | none |
| POST | `/api/online/new-game` | SQLite/Turso | creator key only when configured |
| GET/POST | `/api/online/state`, `preview`, `move`, `exchange`, `pass`, `delete` | SQLite/Turso + game rules | player bearer token |
| POST | `/api/player/active-games` | supplied invite list + optional player metadata | game token per entry |
| POST | `/api/player/history` | completed games | client-supplied `playerId` only |
| GET | `/api/leaderboard` | aggregate stats | public |
| POST | `/api/report-word` | capped report table | public |
| POST | `/api/online/admin/games`, `word-reports` | all active games/reports | creator/admin key |
| GET | SPA/static routes | filesystem | public |

Testirani su health, config, hot-seat state, hot-seat creation, online creation/state na SQLite-u, malformed JSON, auth failure, AI move, Host poisoning i oversized request. Turso nije pozivan uživo.

## 5. Baseline measurements

Uslovi: macOS arm64, Python 3.9.6, localhost, jedan proces, SQLite, warm AI cache, bez mrežnog RTT-a. Raw evidence: [`baseline.json`](backend-audit-assets/baseline.json), [`ai-cache-baseline.json`](backend-audit-assets/ai-cache-baseline.json), [`database-baseline.json`](backend-audit-assets/database-baseline.json).

| Flow | p50 | p95 | p99 | Payload | Offline gzip |
|---|---:|---:|---:|---:|---:|
| health | 0,317 ms | 0,452 ms | 0,521 ms | 33 B | 52 B |
| config | 0,285 ms | 0,346 ms | 0,391 ms | 2.288 B | 920 B |
| hot-seat state | 0,236 ms | 0,265 ms | 0,282 ms | 2.179 B | 468 B |
| new hot-seat game | 0,828 ms | 0,928 ms | 1,181 ms | 2.202 B | 478 B |
| new online game, SQLite | 0,700 ms | 0,762 ms | 0,852 ms | 430 B | 201 B |
| online state, SQLite | 0,470 ms | 0,502 ms | 0,522 ms | 2.195 B | 486 B |
| easy AI move, n=5 | 56,676 ms | 301,194 ms | 301,194 ms | 2.697 B | 640 B |

- Cold process-to-health: 92,613 ms locally; nije Render cold-start.
- Health concurrency 16: 4.392,96 req/s; p95 3,693 ms; 0 server errors.
- Startup RSS: 30.320 KiB; posle AI warm-up 167.456 KiB.
- Soak: 2.000 state zahteva; 182.048 KiB od prvog uzorka do poslednjeg i posle 1 s idle-a.
- Malformed JSON: 400; creator auth failure: 403.

## 6. Overall scorecard

| Category | Score / 10 | Evidence |
|---|---:|---|
| API performance | 8 | Lokalni p95 je <1 ms osim AI; Turso RTT nije uključen. |
| Memory efficiency | 6 | Duplicate AI peak je popravljen, ali normalan warm proces i dalje drži ~164,5 MiB. |
| Database efficiency | 8 | PK lookup-i i nova dva indeksa su dobri; admin listanje ostaje unbounded. |
| Concurrency | 4 | Dva globalna lock-a i unbounded thread-per-request; nema cross-instance CAS-a. |
| AI correctness | 8 | Kandidati i finalni potez prolaze deterministička pravila; nema LLM-a. |
| AI efficiency | 6 | Search ima time/validation budget i bounded cache; indeks je i dalje velik. |
| Reliability | 5 | Timeouts, safe errors i SIGTERM cleanup postoje; Turso multi-write nije atomski. |
| Error handling | 7 | Friendly domain errors i novi correlated safe 500; nema centralne error platforme. |
| Security | 5 | Input cap i header hardening uvedeni; ownership/rate limiting ostaju veliki nedostaci. |
| Observability | 4 | Health, request ID i exception context postoje; nema metrics/traces/SLO alerting-a. |
| Render configuration | 4 | Health path i secrets su dobri; Free plan/stdlib server/unpinned runtime nisu produkcioni. |
| Maintainability | 7 | Nema dependency složenosti i testovi su jaki; `web_server.py` ima >1.400 linija i više odgovornosti. |
| Overall production readiness | 5 | Dobar private beta backend, ne još javni premium production backend. |

- Overall backend quality: **66/100**
- Performance: **78/100**
- Memory safety: **68/100**
- AI quality: **76/100**
- Production readiness: **52/100**

## 7. Performance bottlenecks

1. **AI cache cold-load — fixed.** `functools.lru_cache` je dozvoljavao dva concurrent miss izvršenja. Dve niti su napravile dva indeksa; peak profiler RSS 550.336 KiB i 242.727.829 B traced allocations.
2. **Turso chatty request path — partially optimized.** Svaki preostali `execute` i dalje pravi zaseban HTTPS `/v2/pipeline` poziv i zatvara stream, ali `create_game` je sveden sa pet poziva na jedan batch, a normalni action preflight sa dva read poziva na jedan spojeni read. Lokalni contract test potvrđuje 1 batch za create i 1 read + 1 batch za pass; bez živog Turso okruženja ovo nije dokaz WAN latency poboljšanja.
3. **Global serialization.** Jedan `OnlineStore.lock` serijalizuje sve online igre u procesu, a `HOTSEAT.lock` sav lokalni state. To je prihvatljivo za malu beta instancu, ali ograničava throughput pod realnim game workloadom.
4. **AI je CPU-bound u request thread-u.** Easy endpoint p95 je oko 260–301 ms lokalno; expert budget ide do 1,2 s. Nema cancellation-a kada klijent prekine vezu.
5. **Static fajlovi se čitaju po zahtevu.** Nije hot API putanja i nije menjano bez zasebnog static benchmarka.

## 8. Response-time findings

Posle hardening-a većina business p95 rezultata ostaje ispod 1 ms. Security headeri i request ID povećali su health p95 sa 0,452 na 0,508 ms i smanjili concurrency-16 throughput sa 4.392,96 na 3.990,79 req/s (-9,2%). Ovo je prihvaćen tradeoff za no-store, anti-framing, no-referrer i korelaciju grešaka; apsolutna latencija ostaje mala.

`/api/config` više ne čita i parsira `data/board-layout.json` na svaki zahtev, nego koristi već učitani `PREMIUMS`: p50 0,285 → 0,246 ms (-13,7%), p95 0,346 → 0,283 ms (-18,2%).

Payload-i state/config od oko 2,2 KB bi se offline gzip-om smanjili 58–79%, ali na Render Free 0,1 CPU kompresija malih dinamičkih odgovora nije uvedena bez realnog WAN benchmarka. Statički cache/ETag takođe nije menjan.

## 9. Database findings

Nema ORM-a ni formalnih migracija; `OnlineStore.__init__` idempotentno kreira tabele i indekse. SQL je parametrizovan. Lokalna SQLite konekcija je procesna i zaštićena `OnlineStore.lock`-om.

Potvrđeni full scan-ovi i popravke:

- `completed_players WHERE player_id = ?`: `SCAN cp` → `SEARCH ... idx_completed_players_player_id`; p95 0,647 → 0,080 ms.
- `game_events WHERE game_id = ? GROUP BY player_index`: `SCAN game_events` → `SEARCH ... idx_game_events_game_player`; p95 2,926 → 0,009 ms.

Preostalo:

- `active_games()` čita i JSON-parsira sve partije, bez limita (`src/web_server.py:869`); admin-only, ali raste neograničeno.
- `word_reports()` vraća do 5.000 redova odjednom.
- Leaderboard ima više sortova bez specijalizovanih indeksa; trenutno je tabela mala i nema runtime dokaza da su potrebni.
- `SqliteWordStatus` deli read-only konekciju između hot-seat i online lock domena. SQLite serialized build verovatno radi, ali komentar da postoji jedan spoljašnji lock nije potpuno tačan; status je **Probable**, ne potvrđen kvar.
- Turso query planovi, pool utilization i remote latency nisu dostupni bez testne baze.

## 10. Memory and resource-leak findings

### AI cache

| Metric, 2 concurrent cold loads | Before | After | Change |
|---|---:|---:|---:|
| Distinct result objects | 2 | 1 | duplicate eliminated |
| Peak RSS | 550.336 KiB | 286.768 KiB | -47,9% |
| Peak traced allocation | 242.727.829 B | 126.625.562 B | -47,8% |
| Wall time | 5.667 ms | 2.852 ms | -49,7% |

Single-flight lock sada pokriva samo cold build, rezultat se čuva u LRU cache-u maksimalne veličine četiri. Normalni server warm RSS posle izmene je 168.496 KiB.

### Leak conclusion

Nema potvrđenog memory leak-a. Soak od 2.000 state zahteva posle svih warm/concurrency aktivnosti držao je RSS na 180.208 KiB u svakom uzorku. Razlika između warm RSS-a i prvog soak uzorka (11.712 KiB) nastala je pre prvog zabeleženog intervala tokom concurrent benchmarka/AI aktivnosti i potom se nije povećavala; to je allocator/thread warm-up, ne dokaz curenja.

Globalne kolekcije su ograničene: AI mode cache 4, wildcard cache 256 (clear-all eviction), word reports 5.000. Procesne SQLite konekcije nemaju lifecycle `close`, ali se kreiraju jednom i traju koliko proces; to nije reprodukovan leak.

## 11. AI subsystem findings

- “AI” je lokalni anagram/search algoritam, bez promptova, tokena, eksternih troškova ili prompt injection površine.
- Input je trenutni board/rack; kandidat ide kroz `validate_and_score`; odabrani potez ponovo ide kroz `Game.play_move`. AI nije finalni rules oracle.
- Difficulty ima eksplicitne deadline i validation caps. U retkom slučaju nijednog poteza AI radi exchange/pass.
- Bounded wildcard cache sprečava neograničen rast.
- Najveći problem bio je duplicate cold build i popravljen je regresionim concurrency testom.
- Preostali rizici: CPU rad ostaje sinhron u request niti; deadline se proverava tek periodično; nema cancellation propagation; kvalitet difficulty profila se testira heuristički, ne velikim stabilnim evaluation corpusom u ovom auditu.

OpenAI skill nije korišćen jer runtime nema OpenAI API integraciju. Stari reports pominju jednokratnu offline LLM klasifikaciju reči, ali ona nije deo server putanje.

## 12. Reliability findings

Pozitivno:

- Hot-seat save koristi temp fajl + atomic replace.
- Domain greške imaju stabilne kodove/status; Turso failure postaje user-safe 503.
- Turso ima eksplicitan 10 s timeout.
- Neočekivani GET/POST sada vraća generički 500 sa request ID-em, dok stack ostaje u server logu.
- SIGTERM sada pokreće `shutdown`, a `server_close` se izvršava u `finally` bloku.

Visoki preostali rizici:

- Turso event/snapshot/completion/stat writes nisu jedna transakcija jer je svaki `execute` poseban HTTP pipeline, a `commit()` je no-op. Delimičan failure može ostaviti nekonzistentnost.
- Nema idempotency ključa niti optimistic `revision` uslova za move; više Render instanci može izgubiti update. Free plan je trenutno single-instance, ali arhitektura nije horizontalno bezbedna.
- Retry ne postoji. To sprečava retry storm i duplicate write, ali transient failure odmah ide korisniku. Bounded retry sme doći tek uz idempotency.
- `ThreadingHTTPServer` nema bounded worker pool, per-request deadline ni overload shedding.

## 13. Security findings

Detaljni model je u [`backend-threat-model.md`](backend-threat-model.md).

Uvedeno:

- 64 KiB request cap i 413;
- recovery za malformed/deep JSON;
- safe correlated 500 bez exception teksta;
- uklonjen Python version banner;
- `nosniff`, `DENY`/`frame-ancestors`, `no-referrer`, Permissions-Policy i `no-store` za API;
- kanonski invite origin iz `RECMEC_PUBLIC_BASE_URL` ili Render `RENDER_EXTERNAL_URL`;
- query token se ne upisuje u exception log path.

Preostalo:

- `/api/player/history` veruje client-supplied player ID-u bez auth-a/ownership dokaza.
- Javni singleton hot-seat API može resetovati ili otkriti tuđu lokalnu partiju na istoj instanci.
- Nema rate limiting-a, brute-force zaštite ni bounded concurrency-ja.
- Invite tokeni ostaju u URL-u i mogu procureti kroz istoriju/clipboard/proxy log; no-referrer rešava samo jedan kanal.
- `report-word` je javan i može se spamovati do hard cap-a.
- Nema account/session sistema, pa je authorization capability-based i gruba.
- CORS headeri nisu otvoreni, što je dobra browser default granica; state-changing API ne koristi cookies, pa klasični cookie-CSRF nije primarna pretnja.
- Runtime nema third-party pakete, pa package vulnerability scan nije imao manifest nad kojim bi radio. Nepinovan Python runtime ostaje supply/runtime drift rizik.

## 14. Observability findings

Postoje jeftin health endpoint i novi request ID + redacted exception context (`method`, path bez query-ja). Startup/shutdown se loguju. To je dovoljno za ručni private-beta debug, ne za premium produkciju.

Nedostaju:

- strukturisani access/latency logovi;
- endpoint p50/p95 metrics i error-rate counter;
- RSS/CPU/thread count;
- Turso latency/query count i failure class;
- AI search duration, candidates/validations i deadline exhaustion;
- alerti, dashboards, readiness odvojen od liveness-a i SLO.

Ne dodavati raw player ID, token, prompt/word report note ili proizvoljan error tekst kao metric label.

## 15. Render deployment findings

`render.yaml` ispravno binduje `HOST=0.0.0.0`, koristi `$PORT` kroz aplikaciju, health check `/api/health`, Frankfurt i secrets sa `sync: false`. `RENDER_EXTERNAL_URL` je [zvanična automatska runtime promenljiva](https://render.com/docs/environment-variables), pa invite origin ne mora da veruje Host headeru.

Problemi:

- Render izričito kaže da [Free instance nije za production](https://render.com/docs/free); uspavljuje se posle 15 minuta i spin-up može trajati oko minut.
- Free ima [512 MB RAM i 0,1 CPU](https://render.com/docs/compute-plans). Pre popravke profilisani parallel AI peak je prelazio 512 MB; posle popravke ima razumniji, ali ne veliki headroom.
- Start command je development-grade stdlib server, bez bounded workers, request timeout-a i graceful worker management-a.
- Python nije pinovan; Render trenutno koristi recent default i podržava `PYTHON_VERSION`/`.python-version`, pa deployment može driftovati. Lokalni test je na starom Python 3.9.6.
- Blueprint prati `eksperimenti-sa-codex-ui-prototip`, ne stabilni `main`/release branch.
- Live Render/Turso cold start, egress latency, shutdown i rollback nisu provereni. Lokalnih 63 ms do health-a ne sme se tumačiti kao Render cold-start.

Preporuka radnika: **jedan proces** dok AI indeks drži ~164 MiB warm memorije i hot-seat/online state nisu multi-process safe. Ne povećavati worker count na osnovu CPU formule.

## 16. Implemented optimizations

1. Single-flight bounded AI cache umesto concurrent duplicate `lru_cache` cold builds.
2. `idx_completed_players_player_id` i `idx_game_events_game_player` zasnovani na stvarnim query planovima.
3. `/api/config` koristi već učitani `PREMIUMS`, bez ponovnog file read/JSON parse-a.
4. 64 KiB body limit, safe GET/POST recovery, request correlation, security headers i banner hardening.
5. Kanonski Render/public URL za invite linkove.
6. SIGTERM shutdown + `server_close` lifecycle.

Nisu menjani response schema/status validnih zahteva, pravila, bodovanje, auth ponašanje validnih tokena ni persisted game format.

## 17. Before-and-after measurements

| Flow | Metric | Before | After | Change | Conditions |
|---|---|---:|---:|---:|---|
| AI cache, 2 cold threads | Peak RSS | 550.336 KiB | 286.768 KiB | -47,9% | separate process, tracemalloc enabled |
| AI cache, 2 cold threads | Peak traced allocation | 242,7 MB | 126,6 MB | -47,8% | same 499.716 words |
| AI cache, 2 cold threads | Build wall time | 5.667 ms | 2.852 ms | -49,7% | concurrent cold miss |
| Player history query | p95 | 0,647 ms | 0,080 ms | -87,6% | 10k games / 20k player rows |
| Completion bingo query | p95 | 2,926 ms | 0,009 ms | -99,7% | 120k events |
| `/api/config` | p50 | 0,285 ms | 0,246 ms | -13,7% | localhost, n=100 |
| `/api/config` | p95 | 0,346 ms | 0,283 ms | -18,2% | localhost, n=100 |
| Health throughput | req/s | 4.392,96 | 3.990,79 | -9,2% | concurrency 16, security headers added |
| Health | p95 | 0,452 ms | 0,508 ms | +12,4% | same local machine |
| Easy AI endpoint | p50 / p95 | 56,676 / 301,194 ms | 53,389 / 260,458 ms | directional only | n=5, seed-sensitive; not claimed causal |
| State soak | RSS stability | flat 182.048 KiB | flat 180.208 KiB | no leak signal | 2.000 requests after warm-up |

Raw after evidence: [`after.json`](backend-audit-assets/after.json), [`ai-cache-after.json`](backend-audit-assets/ai-cache-after.json), [`database-after.json`](backend-audit-assets/database-after.json).

## 18. Consolidated findings

| ID | Severity | Category | Evidence | Impact | Recommendation | Effort | Status |
|---|---|---|---|---|---|---|---|
| B-01 | High | Memory/AI | 2 concurrent cold loads: 550.336 KiB, two objects | Render OOM/restart risk | Single-flight bounded cache | Small | Fixed |
| B-02 | High | Authorization | Public `/api/state` + `/api/new-game` shared singleton `HOTSEAT` | Cross-user read/reset on public host | HttpOnly capability session + bounded per-session snapshots | Large | Fixed locally; deploy pending |
| B-03 | High | Authorization | `/api/player/history` accepted only `playerId` | IDOR/history disclosure | Hashed player capability issued from game-token proof | Large | Fixed locally; deploy pending |
| B-04 | High | DoS/concurrency | Unbounded `ThreadingHTTPServer`, no rate limit | Thread/CPU exhaustion | Bounded request slots + bounded token buckets | Medium | Fixed locally; load/deploy pending |
| B-05 | High | Reliability/Turso | One HTTP call per SQL; `commit()` no-op | Partial writes/lost updates | Atomic batch + integer revision + idempotency | Large | Fixed locally; live Turso pending |
| B-06 | High | Deployment | Free plan + stdlib server | Cold starts, low CPU, no production posture | Paid always-on plan + hardened server | Medium | Partial: server bounded; plan still Free |
| B-07 | Medium | Database | Full scans at 20k/120k rows | Growth-dependent latency/CPU | Two targeted indexes | Small | Fixed |
| B-08 | Medium | Error handling | Exception text in POST 500; GET could drop | Info leak and unreliable clients | Safe correlated global recovery | Small | Fixed |
| B-09 | Medium | Security | Baseline Host probe generated attacker origin | Phishing/incorrect invite links | Canonical env/Render external URL | Small | Fixed |
| B-10 | Medium | Security | No body cap/security headers | DoS and browser hardening gap | 64 KiB cap + headers | Small | Fixed |
| B-11 | Medium | Token security | Bearer player token in URL | Token leakage/replay | Session bootstrap + token rotation/revocation | Large | Confirmed |
| B-12 | Medium | External service | Turso created a request for each execute | Remote latency and egress amplification | Batch/persistent client after transaction design | Medium | Partial: create is one batch; action preflight is one joined read plus one batch; other reads remain individual |
| B-13 | Medium | Observability | No latency/error/AI/Turso metrics | Slow incident diagnosis | Bounded-cardinality metrics and redacted access logs | Medium | Confirmed |
| B-14 | Medium | Runtime/deploy | No Python pin; experimental deploy branch | Runtime drift/unreviewed deploy risk | Test supported Python and pin; use release branch | Small | Partial: pin + build test gate added; branch remains |
| B-15 | Medium | Database concurrency | Shared read-only lexicon connection crosses two locks | Possible concurrent connection misuse | Internal serialization or connection-per-thread after benchmark | Medium | Probable |
| B-16 | Medium | Pagination | Admin active games/reports are unbounded | Memory/payload growth | Cursor pagination and server-side limit | Medium | Confirmed |
| B-17 | Low | Config performance | Board JSON parsed per `/api/config` | Avoidable filesystem work | Reuse imported `PREMIUMS` | Small | Fixed |
| B-18 | Low | Compression | ~2,2 KB responses compress well offline | WAN bytes | Re-evaluate at proxy/CDN with CPU/RTT evidence | Small | Accepted risk |

Nema Critical nalaza u trenutnom private-beta threat modelu; B-02/B-03 postaju Critical pre širokog javnog lansiranja sa stvarnim korisničkim podacima.

## 19. Remaining risks

- Live Turso latency, failure injection, query plans i consistency nisu provereni.
- Render cold boot, SIGTERM grace, memory limit i egress nisu provereni na stvarnoj instanci.
- Nema production traffic profila; “najčešći endpoint” je procenjen iz polling dizajna, ne telemetry-ja.
- Nema account auth-a, session revocation-a, audit loga niti data retention politike.
- Nema realnog slow-client, connection flood ili sustained mixed-workload soak testa.
- AI quality audit nije igrao veliki deterministički tournament u ovoj fazi; postojeći game/AI testovi i raniji simulation scripts ostaju osnov.

## 20. Recommended roadmap

### Phase 1 — Correctness and critical reliability

- Objective: atomizovati online potez i sprečiti cross-instance lost update.
- Files: `src/turso_http.py`, `src/web_server.py`, `tests/test_turso_http.py`, online integration tests.
- Work: jedna Turso transaction pipeline; `revision` compare-and-swap; idempotency key; rollback/failure fixtures; disable/sesionizovati public hot-seat.
- Benefit: nema parcijalnog state-a ni duplih poteza.
- Risk/effort: Large; zahteva Turso test bazu i migration/compatibility plan.
- Validation: injected failure na svakoj statement granici, concurrent duplicate submission test, restore equivalence.

### Phase 2 — Performance and memory

- Objective: smanjiti Turso round trips i potvrditi memory headroom na Renderu.
- Files: Turso client/store, deployment benchmark scripts.
- Work: batch reads/writes posle transakcione osnove; mixed state/move benchmark; AI deadline/cancellation instrumentacija; static proxy caching.
- Benefit: niži WAN p95 i CPU/egress trošak.
- Risk/effort: Medium–Large; ne uvoditi cache bez key/scope/TTL/invalidation specifikacije.
- Validation: local latency-injected Turso fixture + test environment p50/p95/p99, RSS peak i correctness diff.

### Phase 3 — AI quality and efficiency

- Objective: dokazati difficulty stabilnost i legalnost na reprezentativnim partijama.
- Files: `src/ai_player.py`, novi deterministic evaluation corpus.
- Work: fixed-seed evaluation po težini, illegal action rate, score distribution, deadline exhaustion, blank-heavy board cases, cancellation check.
- Benefit: predvidljiv premium AI UX.
- Risk/effort: Medium; heuristika se ne menja bez golden/equivalence testova.
- Validation: ≥100 ponovljivih pozicija po težini, 0 illegal moves, latency budget distribution.

### Phase 4 — Security and abuse resistance

- Objective: stvarni identity/ownership i bounded public surface.
- Files: API auth/session layer, profile/history routes, Render/proxy config.
- Work: account ili signed session; ownership za history; token rotation; rate limits po IP/token; report quota; request/concurrency limits.
- Benefit: uklanja B-02/B-03/B-04/B-11.
- Risk/effort: Large; zahteva product odluke i migraciju postojećih lokalnih profila.
- Validation: authorization matrix, replay/revocation, brute-force-safe bounded tests, no secret/token logs.

### Phase 5 — Observability and production operations

- Objective: incident se dijagnostikuje bez reprodukcije na korisniku.
- Files: server lifecycle/middleware, Render config/runbook.
- Work: JSON access logs bez query tokena; endpoint/AI/Turso metrics; readiness; SLO dashboard/alerts; supported Python pin; stable release branch; paid always-on instance.
- Benefit: pouzdan deploy i brzo otkrivanje regresija.
- Risk/effort: Medium; čuvati label cardinality ograničenom.
- Validation: synthetic error/latency alert, deploy/rollback drill, SIGTERM in-flight test.

## 21. Production-readiness checklist

- [x] Health endpoint je jeftin i ne zove Turso/AI.
- [x] Validni API ugovori i game rules imaju regression testove.
- [x] Request body ima limit; malformed/deep JSON je bezbedan.
- [x] Neočekivane greške ne izlažu exception tekst korisniku.
- [x] Turso ima eksplicitan timeout.
- [x] AI cache je bounded i concurrent cold-load je single-flight.
- [x] SIGTERM zatvara server socket.
- [x] Online multi-write je atomski i idempotentan u lokalnim/fake-Hrana testovima; live Turso potvrda je preostala.
- [x] Public hot-seat je izolovan po bounded capability sesiji.
- [x] Player history ima proveru ownership capability-ja.
- [x] Postoje bounded rate/concurrency limiti.
- [ ] Produkcioni server ima bounded concurrency; per-request deadline/slow-client timeout ostaje.
- [ ] Python 3.11.11 je pinovan i build pokreće testove; Render build još nije izvršen.
- [ ] Postoje redacted metrics/logs/alerts.
- [ ] Render/Turso staging failure i load test su prošli.
- [ ] Plan nije Free za produkcioni SLA.

## 22. Final verdict

RečMeč backend je sada merljivo bezbedniji i stabilniji za private beta: eliminisan je konkretan OOM scenario, rastući upiti su indeksirani, config hot path je jeftiniji, a HTTP granica odbija prevelike zahteve i daje bezbedne korelisane greške. Pravila i AI legalnost ostaju centralno validirani, 265 testova prolazi.

Ipak, proizvod nije spreman za zahtevne javne korisnike. Glavna prepreka više nije raw lokalna latency, već model identiteta i stanja: globalni hot-seat, neautentikovana istorija, neatomni Turso writes i thread-per-request server. Sledeći dolar i inženjerski sat treba uložiti u Phase 1 correctness/ownership, a ne u mikrooptimizaciju sub-millisecond endpointa.
