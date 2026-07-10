# Third-Party Notices

Овај пројекат користи следеће компоненте трећих страна.

---

## 1. Serbian Hunspell spelling dictionary (sr.dic, sr.aff)

- **Аутор:** Milutin Smiljanić <msmiljanic.gm@gmail.com>
- **Извор:** LibreOffice dictionaries репозиторијум, директоријум `sr/`,
  commit `5fe575dbcfeb789e2ab2d9731b88ac0dacc4f453` (2019-04-20)
  <https://github.com/LibreOffice/dictionaries/tree/5fe575dbcfeb789e2ab2d9731b88ac0dacc4f453/sr>
- **Лиценца (дословно из README.txt извора):**
  > "Serbian spelling dictionary is developed by Milutin Smiljanic
  > <msmiljanic.gm@gmail.com> and is released under GNU LGPL version 3 or
  > later / MPL version 2 or later / GNU GPL version 3 or later, giving you
  > the choice of one of the three sets of free software licensing terms."
- **Изабрана лиценца у овом пројекту: Mozilla Public License 2.0 (MPL-2.0)**
  — пун текст у [`LICENSES/MPL-2.0.txt`](LICENSES/MPL-2.0.txt).
- **SHA-256 преузетих фајлова:**
  - `sr.aff`: `068bd94a48136ceb577a5a794097024af6ab7fbd82a6f75cad0531cc3bb92e0a`
  - `sr.dic`: `48f4590eb63c2337a53c5a3b89b9071a80ee0d13d786c639a66744ce53803c20`
- **Употреба:** морфолошка база из које је афиксном експанзијом изведен
  лексикон игре (`data/lexicon/processed/*.txt.gz` и SQLite индекс). Ти
  изведени фајлови су **Modifications у смислу MPL-2.0** и дистрибуирају се
  под MPL-2.0. Оригинални материјал: линк изнад и локална копија у
  `data/lexicon/raw/`.

## 2. FrequencyWords — Serbian 50k list (OpenSubtitles 2018)

- **Аутор:** Hermit Dave
- **Извор:** commit `0e18d96445b6cb9a8ca34ab2f88b5056785ac378`
  <https://github.com/hermitdave/FrequencyWords/blob/0e18d96445b6cb9a8ca34ab2f88b5056785ac378/content/2018/sr/sr_50k.txt>
- **Лиценца:** CC-BY-SA 4.0
- **SHA-256:** `c84eaf5e324fe5deb0aa491935bff5e9338b6cd687f6f7aacc56988594a39859`
- **Употреба:** искључиво мерење покривености и генерисање review листа;
  **ниједна реч из ове листе не улази у лексикон**. Share-alike обавезе се
  односе на копију листе у `data/lexicon/raw/` и на извештаје о покривености.

## 3. srLex 1.3 — Inflectional lexicon (CLARIN.SI)

- **Аутор:** Nikola Ljubešić · издавач Jožef Stefan Institute (ЈСИ/ReLDI)
- **Извор:** CLARIN.SI репозиторијум, handle `11356/1233`
  <https://www.clarin.si/repository/xmlui/handle/11356/1233>
- **Лиценца:** CC-BY-SA 4.0
- **SHA-256:** `1177ab49a60965fca0ab12d2c901d54e843bff82e805b33fd4c2d0c49a6ecdf9`
- **Употреба:** искључиво POS/фреквенцијски сигнал за адјудикацију хомографа
  (`scripts/cross_validate_srlex.py`, фаза 3 такмичарског речника — в.
  `docs/takmicarski-recnik-changelog.md`); **ниједна реч из ове листе не
  улази у лексикон** — сваку одлуку доноси AI по правилима из
  `docs/pravila-prihvatanja-reci-v1.md`, применљивo само на леме које
  Hunspell извор већ садржи. Share-alike обавезе се односе на копију фајла у
  `data/lexicon/raw/` и на извештаје о унакрсној провери (`reports/srlex-*`).

## 4. Serbian hyphenation patterns — НЕ КОРИСТИ СЕ

Пакет извора садржи и хифенационе обрасце (Dejan Muhamedagić, LGPL 2.1+);
овај пројекат их **не преузима нити користи**.

---

Ово није правни савет. За дистрибуцију кроз продавнице апликација видети
[`docs/open-source-compliance-plan.md`](docs/open-source-compliance-plan.md).
