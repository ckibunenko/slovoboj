# План усклађености отвореног кода (MPL-2.0 пут)

> **Ово није правни савет.** Документ описује план усклађености који пре
> комерцијалне дистрибуције мора проверити адвокат.

## Тачна лиценцна формулација извора

Из `data/lexicon/raw/README.txt` (дословно):

> Serbian spelling dictionary is developed by Milutin Smiljanic
> <msmiljanic.gm@gmail.com> and is released under **GNU LGPL version 3 or
> later / MPL version 2 or later / GNU GPL version 3 or later**, giving you
> the choice of one of the three sets of free software licensing terms.

**Избор овог пројекта: MPL 2.0** („MPL version 2 or later"). Разлог: MPL је
file-level copyleft — обавезе се односе на MPL-обухваћене фајлове, а не на
апликацију која их користи, што омогућава комерцијалну игру уз отворен
лексикон.

## Шта је MPL-обухваћено (Covered Software / Modifications)

| Компонента | Статус |
|---|---|
| `data/lexicon/raw/sr.dic`, `sr.aff` | оригинал (Covered Software) |
| `data/lexicon/processed/*.txt.gz` (изведене листе речи) | **Modification → MPL-2.0** |
| `data/lexicon/processed/lexicon-v1.sqlite` | **Modification → MPL-2.0** |
| `data/lexicon/*.json` (снапшоти, manifest, review, статуси) | **Modification → MPL-2.0** |
| `data/lexicon/overrides/*.json` | наше допуне лексикона → држимо под MPL-2.0 ради једноставности |

## Шта остаје ВАН MPL слоја (Larger Work)

- `scripts/` и `src/` (pipeline, валидатор) — наш код који *чита* лексикон;
- `data/final-serbian-tile-distribution.json`, `letter-values.json`,
  `board-layout.json` (фазе 1–2, независно од Hunspell материјала);
- сва документација, извештаји, тестови;
- будућа веб-апликација, UI, серверски код, графика, звук.

MPL 2.0 §3.3 експлицитно дозвољава дистрибуцију Covered Software као дела
Larger Work под другом лиценцом, докле год се за MPL-фајлове поштује MPL.

## Обавезе при дистрибуцији (checklist)

1. **Атрибуција:** задржати обавештење о аутору (Milutin Smiljanić) и извору —
   испуњено у `THIRD_PARTY_NOTICES.md`; то обавештење мора бити доступно и
   крајњем кориснику апликације (екран „O aplikaciji / Licence”).
2. **Текст лиценце:** испоручити MPL-2.0 текст (`LICENSES/MPL-2.0.txt`).
3. **Доступност изворне форме** (MPL §3.2): корисник мора моћи да добије
   Source Code Form MPL-фајлова. План: јавни репозиторијум (или download
   страница) са `data/lexicon/raw/` + `data/lexicon/processed/` +
   `overrides/` + build скриптама; апликација линкује ка томе.
4. **Оригинални Hunspell материјал:** линк на пиновани commit
   (в. THIRD_PARTY_NOTICES) + локална копија у `data/lexicon/raw/`.
5. **Наше измене MPL фајлова:** цео pipeline је репродуктибилан
   (`fetch → build → classify → index`), па је „изворна форма измена” управо
   садржај `data/lexicon/` + overrides са евиденцијом сваке ручне одлуке.
6. **CC-BY-SA компонента:** фреквенцијска листа се НЕ испоручује у
   апликацији (build-time алат); ако се икада испоручи, важи CC-BY-SA 4.0.

## Шта адвокат мора проверити пре App Store / Google Play дистрибуције

1. Да ли је наш облик „доступности изворне форме” (јавни репо/линк из
   апликације) довољан за MPL §3.2 у контексту store дистрибуције.
2. Компатибилност MPL обавештења са Apple/Google уговорима о дистрибуцији
   (историјски споран однос store DRM ↔ copyleft; MPL се сматра
   store-компатибилним за file-level copyleft, за разлику од GPL — потврдити).
3. Да ли SQLite индекс као „објектна форма” MPL фајла захтева још нешто осим
   линка на изворну форму (MPL §3.2(a)).
4. Статус имена „Scrabble” — заштићен жиг (Mattel/Hasbro): производ се НЕ СМЕ
   звати Scrabble нити га помињати у маркетингу; потребан оригиналан назив.
5. Да ли се билансирање CC-BY-SA листе (build-time) сматра „адаптацијом” која
   захтева додатне назнаке у документацији која се испоручује.
6. Ревизија тврдњи у апликацији: лексикон се нигде не сме звати „званичним
   српским речником”.

## Тренутни закључак (не-правни)

Комерцијална дистрибуција је **вероватно изводљива уз документовану MPL
усклађеност** — уз обавезну правну проверу тачака изнад. Ниједна позната
чињеница је не блокира.
