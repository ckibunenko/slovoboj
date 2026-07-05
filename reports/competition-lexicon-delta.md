# Competition lexicon delta (фаза 3.5)

Шта се променило када је competition режим отврднут: Hunspell више НИЈЕ аутоматски competition лексикон.

| скуп | облика |
|---|---:|
| Hunspell-генерисано укупно | 2,355,086 |
| **accepted_competition** | **2,317,069** |
| accepted_home_beta | 2,354,727 |
| искључено САМО из competition (нерешени хомографи) | 37,658 |
| review_required (није валидно нигде) | 290 |
| rejected (леме извора) | 66,202 |
| вулгарно (опциони флег) | 69 |
| хомограф-лема без одлуке | 7,333 |

Хомограф одлуке до сада: 100 GENERAL_WORD_CONFIRMED, 3 PROPER_NOUN_CONFIRMED.

## Топ 100 најчешћих речи ван competition скупа (review/beta), по фреквенцији

| ранг | токен | канон | статус |
|---|---|---|---|
| 184 | ok | ОК | review |
| 310 | tko | ТКО | review |
| 372 | sta | СТА | review |
| 399 | jel | ЈЕЛ | review |
| 653 | netko | НЕТКО | review |
| 801 | cu | ЦУ | review |
| 821 | isuse | ИСУСЕ | review |
| 844 | gdine | ГДИНЕ | review |
| 848 | nitko | НИТКО | review |
| 860 | gđo | ГЂО | review |
| 1121 | točno | ТОЧНО | review |
| 1130 | džek | ЏЕК | review |
| 1132 | jos | ЈОС | review |
| 1142 | nesto | НЕСТО | review |
| 1145 | zasto | ЗАСТО | review |
| 1243 | božić | БОЖИЋ | review |
| 1298 | znas | ЗНАС | review |
| 1303 | ustvari | УСТВАРИ | review |
| 1317 | jack | ЈАЦК | review |
| 1346 | tv | ТВ | review |
| 1400 | čarli | ЧАРЛИ | review |
| 1466 | džo | ЏО | review |
| 1468 | ser | СЕР | beta_only |
| 1469 | cemo | ЦЕМО | review |
| 1477 | nece | НЕЦЕ | review |
| 1480 | vec | ВЕЦ | review |
| 1507 | frenk | ФРЕНК | review |
| 1514 | džon | ЏОН | review |
| 1517 | fbi | ФБИ | review |
| 1535 | al | АЛ | review |
| 1553 | mozda | МОЗДА | review |
| 1636 | majk | МАЈК | review |
| 1646 | don | ДОН | beta_only |
| 1702 | nista | НИСТА | review |
| 1742 | ben | БЕН | review |
| 1751 | john | ЈОХН | review |
| 1757 | mark | МАРК | review |
| 1774 | gosp | ГОСП | review |
| 1810 | samnom | САМНОМ | review |
| 1820 | michael | МИЦХАЕЛ | review |
| 1831 | charlie | ЦХАРЛИЕ | review |
| 1840 | ijudi | ИЈУДИ | review |
| 1863 | frank | ФРАНК | review |
| 1884 | mozes | МОЗЕС | review |
| 1926 | moze | МОЗЕ | review |
| 1929 | henri | ХЕНРИ | review |
| 1950 | džone | ЏОНЕ | review |
| 1998 | dnk | ДНК | review |
| 2022 | bob | БОБ | beta_only |
| 2067 | joe | ЈОЕ | review |
| 2094 | george | ГЕОРГЕ | review |
| 2120 | nik | НИК | review |
| 2164 | majkl | МАЈКЛ | review |
| 2168 | zelim | ЗЕЛИМ | review |
| 2175 | ana | АНА | review |
| 2195 | mike | МИКЕ | review |
| 2215 | piter | ПИТЕР | review |
| 2272 | hari | ХАРИ | review |
| 2298 | hmm | ХММ | review |
| 2305 | džoni | ЏОНИ | review |
| 2338 | mislis | МИСЛИС | review |
| 2355 | and | АНД | review |
| 2381 | rej | РЕЈ | review |
| 2420 | americi | АМЕРИЦИ | review |
| 2439 | morat | МОРАТ | review |
| 2485 | džejn | ЏЕЈН | review |
| 2488 | david | ДАВИД | review |
| 2495 | džordž | ЏОРЏ | review |
| 2581 | džejms | ЏЕЈМС | review |
| 2584 | džej | ЏЕЈ | review |
| 2598 | maks | МАКС | review |
| 2623 | mjeseci | МЈЕСЕЦИ | beta_only |
| 2624 | covek | ЦОВЕК | review |
| 2627 | ces | ЦЕС | review |
| 2647 | džimi | ЏИМИ | review |
| 2655 | karen | КАРЕН | review |
| 2662 | martin | МАРТИН | beta_only |
| 2664 | leo | ЛЕО | review |
| 2674 | aleks | АЛЕКС | review |
| 2690 | london | ЛОНДОН | review |
| 2704 | imas | ИМАС | review |
| 2710 | edi | ЕДИ | review |
| 2726 | cemu | ЦЕМУ | review |
| 2757 | marija | МАРИЈА | review |
| 2776 | hoces | ХОЦЕС | review |
| 2777 | bobi | БОБИ | beta_only |
| 2781 | robert | РОБЕРТ | review |
| 2799 | cekaj | ЦЕКАЈ | review |
| 2808 | shvaćam | СХВАЋАМ | review |
| 2810 | pariz | ПАРИЗ | review |
| 2825 | jane | ЈАНЕ | review |
| 2847 | džejk | ЏЕЈК | review |
| 2856 | rak | РАК | beta_only |
| 2866 | ii | ИИ | review |
| 2889 | paul | ПАУЛ | review |
| 2913 | mjesec | МЈЕСЕЦ | beta_only |
| 2928 | mozemo | МОЗЕМО | review |
| 2938 | emili | ЕМИЛИ | review |
| 2951 | lisa | ЛИСА | beta_only |
| 2952 | kejt | КЕЈТ | review |

## Топ 100 најчешћих речи које недостају у извору (нису ни у једном скупу)

| ранг | токен | канон-кандидат |
|---|---|---|
| 928 | jebi | ЈЕБИ |
| 1286 | kurac | КУРАЦ |
| 1777 | jebem | ЈЕБЕМ |
| 2306 | jebeš | ЈЕБЕШ |
| 4309 | апос | АПОС |
| 4682 | jebe | ЈЕБЕ |
| 5010 | ričard | РИЧАРД |
| 5036 | isusa | ИСУСА |
| 5073 | imat | ИМАТ |
| 5099 | kazes | КАЗЕС |
| 5121 | den | ДЕН |
| 5146 | daniel | ДАНИЕЛ |
| 5185 | jo | ЈО |
| 5189 | met | МЕТ |
| 5208 | ijude | ИЈУДЕ |
| 5224 | marti | МАРТИ |
| 5240 | itko | ИТКО |
| 5268 | šon | ШОН |
| 5284 | nazvat | НАЗВАТ |
| 5287 | roberte | РОБЕРТЕ |
| 5342 | mišel | МИШЕЛ |
| 5346 | maria | МАРИА |
| 5348 | smit | СМИТ |
| 5369 | meg | МЕГ |
| 5374 | anna | АННА |
| 5406 | vil | ВИЛ |
| 5469 | johne | ЈОХНЕ |
| 5471 | matt | МАТТ |
| 5480 | dejv | ДЕЈВ |
| 5524 | lmam | ЛМАМ |
| 5525 | gordon | ГОРДОН |
| 5534 | šone | ШОНЕ |
| 5548 | duso | ДУСО |
| 5555 | predpostavljam | ПРЕДПОСТАВЉАМ |
| 5564 | džeki | ЏЕКИ |
| 5568 | mel | МЕЛ |
| 5569 | vegas | ВЕГАС |
| 5583 | keti | КЕТИ |
| 5611 | uciniti | УЦИНИТИ |
| 5620 | miki | МИКИ |
| 5632 | africi | АФРИЦИ |
| 5644 | aii | АИИ |
| 5682 | shvaćaš | СХВАЋАШ |
| 5701 | tjedana | ТЈЕДАНА |
| 5703 | moci | МОЦИ |
| 5719 | rajan | РАЈАН |
| 5723 | carl | ЦАРЛ |
| 5736 | tejlor | ТЕЈЛОР |
| 5743 | neces | НЕЦЕС |
| 5745 | dik | ДИК |
| 5766 | nemogu | НЕМОГУ |
| 5775 | desava | ДЕСАВА |
| 5779 | fibi | ФИБИ |
| 5785 | dijego | ДИЈЕГО |
| 5819 | coveka | ЦОВЕКА |
| 5820 | hong | ХОНГ |
| 5846 | frenki | ФРЕНКИ |
| 5867 | evropi | ЕВРОПИ |
| 5890 | kerol | КЕРОЛ |
| 5897 | jones | ЈОНЕС |
| 5916 | albert | АЛБЕРТ |
| 5922 | odlicno | ОДЛИЦНО |
| 5934 | noci | НОЦИ |
| 5945 | julie | ЈУЛИЕ |
| 5951 | tobi | ТОБИ |
| 5968 | dean | ДЕАН |
| 5979 | kejti | КЕЈТИ |
| 5986 | jackie | ЈАЦКИЕ |
| 5989 | lori | ЛОРИ |
| 5993 | maggie | МАГГИЕ |
| 6010 | that | ТХАТ |
| 6014 | kol | КОЛ |
| 6017 | dosao | ДОСАО |
| 6035 | is | ИС |
| 6036 | oliver | ОЛИВЕР |
| 6064 | harper | ХАРПЕР |
| 6088 | zeli | ЗЕЛИ |
| 6130 | chloe | ЦХЛОЕ |
| 6134 | beti | БЕТИ |
| 6145 | donna | ДОННА |
| 6152 | rebeka | РЕБЕКА |
| 6165 | ros | РОС |
| 6181 | smith | СМИТХ |
| 6184 | londona | ЛОНДОНА |
| 6187 | andrea | АНДРЕА |
| 6246 | rik | РИК |
| 6252 | pejdž | ПЕЈЏ |
| 6274 | braun | БРАУН |
| 6293 | vece | ВЕЦЕ |
| 6295 | džoi | ЏОИ |
| 6297 | brian | БРИАН |
| 6316 | cega | ЦЕГА |
| 6324 | gđe | ГЂЕ |
| 6345 | carter | ЦАРТЕР |
| 6347 | josh | ЈОСХ |
| 6351 | džonson | ЏОНСОН |
| 6357 | re | РЕ |
| 6379 | ričarde | РИЧАРДЕ |
| 6386 | nasa | НАСА |
| 6390 | big | БИГ |

Напомена: листе су директан излаз анализе фреквенцијске листе (титлови — има
крњих облика, ијекавице и страних имена); служе као приоритет за лексикографску ревизију.
