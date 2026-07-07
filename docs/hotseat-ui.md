# Hot-seat UI за 2 играча (фаза 5)

Локална веб-игра за 2 играча на истом уређају, уз локални AI режим и први
online invite API. Циљ фазе: **најбоље могуће 2-player искуство** преко истог
Python engine-а, без дуплирања правила у frontend-у.

## Архитектура

**Локални Python сервер (stdlib) + vanilla JS frontend.** Без спољних
зависности, ради офлајн.

Кључна одлука: **логика игре остаје у Python engine-у из фаза 1–4** — сервер
је танак слој око `game.py`/`game_engine.py`, а frontend само приказује стање
и шаље потезе. Тако нема дуплирања правила у JS-у (један извор истине), а
речник (79 MB SQLite) остаје на серверу. Online invite режим користи исти
engine и додаје SQLite storage за више паралелних партија.

```
web/index.html  web/style.css  web/app.js     ← frontend (приказ + унос)
        │  fetch JSON
        ▼
src/web_server.py  (ThreadingHTTPServer, stdlib)
        │  позива
        ▼
src/game.py → src/game_engine.py → SQLite лексикон   (фазе 1–4, непромењено)
```

## Покретање

```bash
python3 src/web_server.py            # http://127.0.0.1:8787
python3 src/web_server.py --port 9000
HOST=0.0.0.0 PORT=8787 python3 src/web_server.py
```

Отвори адресу у прегледачу, унеси имена, изабери дужину партије, играј.
Локални default намерно слуша само `127.0.0.1`; за hosting или LAN тест може
се поставити `HOST=0.0.0.0`, а многи hostinzi сами дају `PORT`.

## Autosave

Сервер аутоматски чува активну hot-seat партију у
`.local/saves/hotseat-current.json` после нове партије, одиграног потеза,
замене и прескакања потеза. `.local/` је локални runtime директоријум и не
улази у git.

Ако се browser затвори, партија је и даље доступна док сервер ради. Ако се
сервер рестартује, при старту учитава последњи autosave и `/api/state` враћа
наставак исте партије.

Online invite партије се чувају у једном од два backend-а:

- **локални SQLite фајл** (`.local/online/slovoboj-online.sqlite`,
  подразумевано) — за локални развој и тестове, без спољних зависности;
- **Turso** (managed libSQL преко HTTPS-а) — у продукцији, кад су
  постављене `TURSO_DATABASE_URL` и `TURSO_AUTH_TOKEN`. `OnlineStore` бира
  backend аутоматски при старту (`src/turso_http.py`, танак клијент над
  `/v2/pipeline` API-јем, без pip зависности). Ово омогућава hosting на
  free tier-у код кога је локални filesystem ephemeral (нпр. Render free)
  а да online партије ипак преживе restart/redeploy.

Свака online партија има `gameId` и два приватна player token-а, па сваки
линк види само сталак свог играча. За локални backend, путања се може
поставити преко `SLOVOBOJ_LOCAL_DIR` или директно `SLOVOBOJ_ONLINE_DB`.

За затворену beta верзију може да се постави env променљива
`SLOVOBOJ_ONLINE_CREATE_KEY`. Када је постављена, online партију може да
креира само особа која зна тај creator код; играчима се шаљу само invite
линкови са њиховим player token-ом. Исти creator код отвара admin листу
активних online партија, па admin може поново да копира изгубљене invite
линкове без откривања ове листе играчима.

## API

| рута | шта ради |
|---|---|
| `GET /api/config` | поени слова, премијум поља, преети, ознака речника |
| `GET /api/state` | стање табле, скорови, **само сталак тренутног играча** (hot-seat приватност) |
| `POST /api/new-game` | `{preset, playerNames, seed?}` — нова партија |
| `POST /api/preview` | `{placements}` — суви прорачун речи и поена без играња (casual UX) |
| `POST /api/move` | `{placements}` — одигра потез; нелегалан → 400 + српска порука, без казне |
| `POST /api/exchange` | `{tiles}` — замена плочица |
| `POST /api/pass` | прескакање потеза |
| `GET /api/health` | health check за hosting |

`placements` = `[{row, col, letter, isBlank}]`; бланко носи изабрано слово
и `isBlank:true`.

Online API:

| рута | шта ради |
|---|---|
| `POST /api/online/new-game` | креира 2-player online партију и враћа два invite линка |
| `GET /api/online/state?game=...&token=...` | стање партије и само сталак власника token-а |
| `POST /api/online/preview` | суви прорачун само ако је тај player на потезу |
| `POST /api/online/move` | одигра online потез и снима snapshot (локални SQLite или Turso) |
| `POST /api/online/exchange` | замена плочица у online партији |
| `POST /api/online/pass` | прескакање online потеза |
| `POST /api/online/admin/games` | admin листа активних online партија и оба player линка |

Ако је `SLOVOBOJ_ONLINE_CREATE_KEY` активан, `POST /api/online/new-game` мора
послати `createKey` у JSON телу или `X-Slovoboj-Create-Key` header. Остале
online руте користе player token из invite линка. Admin рута увек захтева
подешен и исправан creator код.

## UX детаљи

- **Табла 15×15** са обојеним премијумима и легендом; последњи потез
  истакнут.
- **Полагање**: клик на плочицу па клик на поље, или drag-and-drop. Клик на
  привремену плочицу враћа је на сталак.
- **Бланко**: при полагању отвара избор слова (30 дугмади азбуке); вреди 0.
- **Live preview**: чим поставиш плочице, панел испод табле показује које речи
  настају и колико поена (или зашто потез није валидан) — без трошења потеза.
- **Hot-seat приватност**: после сваког потеза екран „Предај уређај: <име>”
  сакрива таблу док следећи играч не потврди да је спреман, па се његов
  сталак не види случајно.
- **Casual правила**: нелегалан потез се одбија поруком, играч исправља без
  казне (подразумевано, по одлуци за 2-player default).
- **Beta ознака речника** видљива у заглављу (речник није ауторитативан).
- Замена (избор плочица) и прескакање потеза са потврдом; крај партије приказује табелу
  резултата и ко је изашао.
- **Online invite**: нова партија генерише два приватна линка; frontend ради
  polling и приказује in-app обавештење када противник одигра и ред дође на тебе.
- **AI режим**: други играч је локални `MediumAI`, који генерише легалне потезе
  истим validator-ом као људски играчи и бира из ужег скупа добрих потеза, не
  увек апсолутно најбољи greedy потез.

## Подразумевана конфигурација (по одлуци 2-player валидације)

2 играча · класик 100+2 · home_beta речник · casual валидација ·
преети дужине: **класик 100+2 / брза 80+2 / блиц 60+2**.

## Јавни online deployment

`127.0.0.1` је само локални рачунар. За игру преко MacBook/iPhone са другом
особом потребан је јавни HTTPS backend. Код већ има game ID, invite линкове,
тајни token по играчу, server-side валидацију потеза и polling стања.
Deployment: **Render free tier** (компјутација) + **Turso** (трајно чување
online партија, преживљава Render-ов ephemeral filesystem/spin-down) —
детаљи испод.

За приватни playtest deployment: поставити `SLOVOBOJ_ONLINE_CREATE_KEY` на
дуг, непогодив код, креирати партију са тим кодом и слати tester-има само
њихове invite линкове. Без creator кода непознати посетиоци не могу да праве
нове online партије.

Минималне env променљиве за hosting:

| env | сврха |
|---|---|
| `HOST=0.0.0.0` | процес слуша јавни interface унутар hostinga |
| `PORT` | порт који hosting додели процесу |
| `SLOVOBOJ_ONLINE_CREATE_KEY` | приватни beta creator код |
| `TURSO_DATABASE_URL` | libSQL/Turso URL базе (продукцијски online storage) |
| `TURSO_AUTH_TOKEN` | Turso auth token (secret) |
| `SLOVOBOJ_LOCAL_DIR` | опционо, само за локални backend: директоријум за save/SQLite |
| `SLOVOBOJ_ONLINE_DB` | опционо, само за локални backend: тачна путања online SQLite базе |

Render Blueprint и ручни smoke test су описани у
[private online playtest deployment](private-online-playtest-deployment.md).

Касније: налози, browser push/email обавештења, више истовремених партија по
кориснику, reconnect UX и архива.

## Ван опсега (следеће)

3–4 играча у UI-ју (engine већ подржава; треба прилагодити екран), налози,
ранг-листе и push/email обавештења.

## Верификација

`tests/test_web_server.py` вози цео ток партије кроз прави HTTP (нова игра,
преети мењају кесу, hot-seat приватност сталка, легалан потез, нелегалан без
казне, autosave/restore, замена/прескакање, крај на 6 потеза, блокиран path
traversal, online invite privacy/turn enforcement/restore, статика).
`tests/test_ai_player.py` покрива генератор легалних AI потеза и medium избор
који није увек чист greedy максимум.
