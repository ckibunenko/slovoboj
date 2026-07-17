# Српски Scrabble

Веб-апликација за српску варијанту Scrabble игре (до 4 играча) — у изради по фазама.

## Фаза 1 (завршена): расподела словних плочица

Истражена и симулацијом потврђена оптимална расподела плочица за српску ћирилицу
(30 слова; Љ, Њ, Џ су увек **једна плочица / један знак**, никад диграфи).

**Резултат: 100 словних плочица + 2 бланка = 102 укупно · 40% самогласника.**

| | |
|---|---|
| А Е И О | ×9 |
| Н | ×7 |
| С | ×6 |
| М Т | ×5 |
| Д Ј Р У | ×4 |
| В К Л | ×3 |
| П | ×2 |
| Б Г Ж З Ф Х Ц Ч Ш Ђ Љ Њ Ћ Џ | ×1 |
| бланко | ×2 |

Цело истраживање (извори, три упоређена модела, симулација 100.000 руку по моделу,
образложења): [`docs/serbian-tile-distribution-research.md`](docs/serbian-tile-distribution-research.md)

## Фаза 2 (завршена): поени слова и табла

Поени = сурприсал модел (-log10 фреквенције, скала 1–10) + морфолошки попуст −1 за
носиоце наставака. Укупан фонд **207 поена** (енглески: 187), просечна рука 14,5.

| Поени | Слова |
|---:|---|
| 1 | А О И Е Н Р С |
| 2 | Т Д У М Ј Л |
| 3 | В К П |
| 4 | З Б Г Ш |
| 5 | Ц Ч |
| 6 | Ћ Х Ж Њ Љ |
| 7 | Ђ Ф |
| 10 | Џ |
| 0 | бланко ×2 |

Табла: **класичан 15×15 распоред** премијум поља (8 TW, 17 DW, 12 TL, 24 DL) —
језички независан и деценијама тестиран за 2–4 играча.
Детаљи: [`docs/serbian-letter-values-and-board.md`](docs/serbian-letter-values-and-board.md)

## Фаза 3 (завршена): лексикон и валидација речи

**`serbian-game-lexicon-v1`**, изведено из ревидираног извора (Hunspell sr,
тролиценца LGPL 3+/MPL 2+/GPL 3+, изабран MPL 2.0 — [ревизија
лиценци](docs/source-and-license-audit.md), [notices](THIRD_PARTY_NOTICES.md))
потпуном афиксном експанзијом (185.354 леме × 35.613 правила). Покривеност
топ 5.000 најчешћих речи: ~95%, пондерисано употребом: ~97%.

- **Валидатор** ([`src/word_validator.py`](src/word_validator.py)) ради офлајн,
  враћа структуриран резултат са reasonCode-ом; ћирилица је ауторитативна,
  латиница иде кроз **lexicon-aware транслитерацију** (`injekcija` →
  ИНЈЕКЦИЈА, `nadživeti` → НАДЖИВЕТИ — никад наивно lj→љ; двосмислен унос
  враћа `AMBIGUOUS_LATIN_INPUT`). [Политика транслитерације](docs/latin-input-and-transliteration-policy.md)
- Два режима: `home` / `competition` ([политика](docs/lexicon-policy.md));
  вулгаризми иза опционог флега; властита имена ван игре.
- Репродуктибилан pipeline са пинованим изворима и SHA-256 хешевима
  ([дизајн](docs/serbian-game-lexicon-design.md), manifest у
  `data/lexicon/manifest.json`); све ручне измене кроз евидентиране
  overrides фајлове.
- 76 unit тестова + скрипта интегритета + [извештај о покривености](reports/lexicon-coverage-and-quality.md).
- [Позната ограничења](docs/known-limitations.md) — поштено набројана.

```bash
# изградња лексикона из извора (детерминистична)
python3 scripts/fetch_or_import_lexicon_sources.py
python3 scripts/build_lexicon.py
python3 scripts/build_lookup_index.py

# провере
python3 scripts/validate_lexicon_integrity.py
python3 scripts/analyze_lexicon_coverage.py
python3 -m unittest discover tests

# валидација речи
python3 src/word_validator.py љубав --mode home
python3 src/word_validator.py Beograd --mode competition
```

## Фаза 3.5 (завршена): Competition hardening + game-play валидација

Статус фазе 3 коригован: **competition режим није ауторитативан** док постоје
нерешени кандидати. Уведена су четири експлицитна скупа
([детаљи](docs/phase-3-5-competition-lexicon-hardening.md)):

| скуп | облика | валидан у |
|---|---:|---|
| `accepted_competition` | ~2,32M | competition + home |
| `accepted_home_beta` | ~2,35M | само home (**beta**, неауторитативан) |
| `review_required` | 292 + 7.340 лема-парадигми | нигде (интерни флег само за анализу) |
| `rejected` | 66.202 леме | никад |

- **Хомограф политика**: GENERAL_WORD_CONFIRMED / PROPER_NOUN_CONFIRMED /
  AMBIGUOUS_NEEDS_REVIEW — општа реч се не блокира због истоименог топонима;
  нерешени случајеви су само у home_beta; ктетици (српски, дунавски) остају у
  competition. Одлуке искључиво кроз евидентиране override-е.
- **Quality gate**: 502 ручно дефинисана очекивања
  ([фајл](data/test-cases/manual-lexicon-quality-gate-v1.json)) — пролази
  502/502; открио и исправио 12 хомографа основног вокабулара + рупу НАЈГОРИ.
- **Game-play валидација над стварним речником**
  ([резултати](reports/gameplay-wordability-summary.md)): 99,53% руку игра
  бар једну реч; бинго 18,4% (24,1% са бланком); Model C потврђен против
  варијанти З/Ш×2 (гора) и 106 плочица (без добити); anchor 99,2%, просечан
  најбољи потез ~15,6 поена.
- **Licence compliance**: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md),
  [LICENSES/MPL-2.0.txt](LICENSES/MPL-2.0.txt),
  [план усклађености](docs/open-source-compliance-plan.md) (није правни савет).

```bash
python3 scripts/classify_lexicon_status.py       # емисија статусних скупова
python3 scripts/run_manual_quality_gate.py       # 502 ручна очекивања
python3 scripts/evaluate_rack_wordability.py     # 100k руку против речника
python3 scripts/compare_tile_candidates_with_lexicon.py
python3 scripts/evaluate_anchor_wordability.py   # board-aware мини-тестови
```

## Структура

```
data/
  tile-distribution-model-a.json        # Model A — строго по фреквенцији
  tile-distribution-model-b.json        # Model B — балансиран за игривост
  tile-distribution-model-c.json        # Model C — агресивно за игривост (победник)
  final-serbian-tile-distribution.json  # коначна расподела (= Model C + 2 бланка)
  letter-values.json                    # поени по слову (сурприсал + морф. попуст)
  board-layout.json                     # 15×15 табла, премијум поља
docs/
  serbian-tile-distribution-research.md # фаза 1: истраживање расподеле
  serbian-letter-values-and-board.md    # фаза 2: поени и табла
src/
  serbian_text.py                       # писмо, NFC, кандидати латиница→ћирилица
  word_validator.py                     # валидатор речи (офлајн, reason кодови)
  game_engine.py                        # табла, потези, бодовање (фаза 4)
  game.py                               # ток партије 2–4 играча (фаза 4)
scripts/
  simulate_tile_hands.py                # симулација 100k руку од 7 плочица (seed 20260704)
  validate_tile_distribution.py         # валидација JSON спецификација расподеле
  analyze_letter_values.py              # фонд поена, монотоност, вредност руке
  validate_board_layout.py              # валидација табле (симетрија, бројеви поља)
  …                                     # + pipeline лексикона и симулације (фазе 3–4)
```

## Покретање

```bash
python3 scripts/validate_tile_distribution.py   # провера спецификација расподеле
python3 scripts/simulate_tile_hands.py          # симулација и упоредни извештај
python3 scripts/validate_board_layout.py        # провера табле
python3 scripts/analyze_letter_values.py        # анализа поена
```

Обе скрипте раде без спољних зависности (стандардна библиотека, Python 3.8+).
Симулација користи фиксни seed, па је излаз поновљив.

## Фаза 4 (завршена): правила игре и механика за 2–4 играча

Комплетно језгро игре, офлајн, без UI ([правила](docs/game-rules.md)):

- **`src/game_engine.py`** — табла 15×15, валидација потеза (линија,
  континуитет, центар, додир), све укрштене речи против лексикона,
  премијуми само за нове плочице, бинго +50, бланко = 0 поена;
- **`src/game.py`** — кеса (100+2), сталци од 7, потез/замена/пас, крај
  партије (излазак или 6 потеза без поена), завршно бодовање, опциони
  строги режим (нелегалан потез губи ред) и режими речника home/competition;
- **симулација целих партија** (`scripts/simulate_full_games.py`) — greedy
  играчи над стварним речником; генератор потеза преко анаграм-индекса, а
  сваки потез пролази исти `validate_and_score` као у стварној игри.
  Резултати: [reports/full-game-simulation.md](reports/full-game-simulation.md)
- **2-player валидација** (`scripts/analyze_two_player_experience.py`) —
  главни формат посебно испитан (границе вештине greedy↔random, кесе
  102/82/62, експлозивност потеза, предност првог играча). **Закључак:
  100+2 је добар default; пресети „брза 80+2” и „блиц 60+2” подржани.**
  [reports/two-player-experience.md](reports/two-player-experience.md)

```bash
python3 -m unittest discover tests          # сви тестови (укљ. engine)
python3 scripts/simulate_full_games.py      # 40 партија × {2,4} играча
```

## Фаза 5: web UI, online invite MVP и AI

Локална веб-игра за 2 играча на истом уређају, online invite MVP за 2 играча
и локални AI противник средње тежине. Танак Python сервер (stdlib) око
engine-а из фазе 4 + vanilla JS frontend; логика игре остаје у Python-у
(један извор истине). [Детаљи](docs/hotseat-ui.md).

```bash
python3 src/web_server.py            # → http://127.0.0.1:8787
HOST=0.0.0.0 PORT=8787 python3 src/web_server.py
```

- табла 15×15 са премијумима, drag-and-drop/клик полагање, бланко-picker;
- **live preview** речи и поена пре потврде потеза (casual);
- **hot-seat приватност**: „предај уређај” екран крије сталак између играча;
- пресети дужине (класик 100+2 / брза 80+2 / блиц 60+2), избор речника
  (`standard` када је локални индекс присутан, иначе `strict`, плус `beta`);
- **online invite**: приватан линк по играчу, Turso/SQLite storage, polling
  обавештење када је твој ред;
- **private beta gate**: `RECMEC_ONLINE_CREATE_KEY` ограничава ко може да
  прави нове online партије;
- **AI режим**: други играч је medium AI, не савршено greedy;
- API тестови кроз прави HTTP (`tests/test_web_server.py`);
- **e2e smoke тестови у правом Chromium-у** (`tests/test_e2e_gameplay.py`):
  фокусно увећање табле на уским екранима, мобилни HUD, бланко бирач,
  hot-seat приватност, тастатурно полагање, сатови, online reconnect.
  Аутоматски се прескачу без browser окружења; локално их укључује
  `pip install playwright && playwright install chromium`.

За приватно online тестирање преко интернета види
[private online playtest deployment](docs/private-online-playtest-deployment.md).

Подразумевано: 2 играча · класик 100+2 · `standard` ако је локални
reference-filtered индекс присутан, иначе `strict` · casual (нелегалан потез
без казне).

## Фаза 5.5 (завршена): бесплатан јавни online deployment

Online партије сада могу да се чувају на **Turso** (бесплатна, екстерна
libSQL база преко HTTPS-а, без pip зависности — `src/turso_http.py`) уместо
искључиво на локалном SQLite фајлу. Ово омогућава hosting на **Render free
tier**-у (`render.yaml`: `plan: free`, без persistent диска), чији је локални
filesystem ephemeral — Turso партије преживљавају restart/spin-down.
Локални dev workflow (hot-seat, `python3 src/web_server.py`) остаје потпуно
непромењен и и даље користи локални SQLite fajl кад Turso env varijable нису
постављене. Детаљи: [private online playtest
deployment](docs/private-online-playtest-deployment.md).

## Следеће фазе (планирано)

1. Извршити ручне Turso/Render provisioning кораке и урадити прави deploy
2. 3–4 играча у UI-ју (engine већ подржава)
3. Лексикографска ревизија хомографа (пут до ауторитативног competition режима)
