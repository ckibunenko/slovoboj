# Analitika poseta

Admin pregled je dostupan na `/admin` i zahteva `RECMEC_ADMIN_KEY`. Analitika se
uključuje samo kada su istovremeno postavljeni `RECMEC_ANALYTICS_ENABLED=1`,
`RECMEC_ANALYTICS_SALT` i admin ključ.

## Period pregleda

Pregled nudi 7, 30, 90 i 365 dana. Dnevni zbirovi (posetioci, pregledi,
pokrenute partije, rute) se ne brišu, pa godišnji prikaz pokriva sve dane od
kada podaci postoje; tabela je tada po mesecima. Lokacije i spisak posetilaca
se i u godišnjem prikazu odnose samo na poslednjih 35 dana.

## Uklanjanje sopstvenih poseta

- Uspešna admin prijava automatski postavlja potpisani `HttpOnly` opt-out kolačić
  i uklanja događaje tog pregledača koji još postoje u periodu zadržavanja.
- Admin može dodatno da isključi trenutnu javnu mrežu. U bazi se čuva samo HMAC
  mrežne adrese, nikada sama IP adresa. Pravilo ističe posle 90 dana.
- Nova analitika može precizno da ukloni posete i pokretanja partija konkretnog
  pseudonimnog posetioca. Kod starih zbirnih podataka mogu se ukloniti dnevni
  jedinstveni identifikatori, ali se istorijski zbir pregleda ne može pouzdano
  razdvojiti po posetiocu.
- Produkcijski podaci su jednokratno vraćeni na nulu migracijom
  `reset-analytics-2026-07-18-v1`. Marker ostaje u bazi kako restart ili naredni
  deploy ne bi ponovo obrisao nove posete; mrežna opt-out pravila se ne brišu.

## Šta se ne broji

- Zahtevi bez user-agenta i poznati botovi, merači brzine, nadzor dostupnosti i
  HTTP biblioteke (spisak je u `src/traffic_analytics.py`).
- Automatizovani pregledači: stranica ne šalje zahtev za brojanje kada je
  `navigator.webdriver` uključen, pa testovi i provere posle objave ne ulaze u
  statistiku ni kada se predstave običnim user-agentom.
- Renderov health check i sam deploy: broje se samo javne rute koje otvori
  pregledač (`/`, `/igraj`, `/botovi`, `/pravila`, `/partije`, `/igra`), nikada
  `/api/health`, `/admin` ni API pozivi.
- Pregledači u kojima je obavljena admin prijava i mreže koje je admin isključio.
  Admin poseta sa isključene mreže produžava pravilo na novih 90 dana (najviše
  jednom dnevno). Kada se javna adresa mreže promeni, mrežu treba isključiti ponovo.

## Identitet i lokacija

Pregledač dobija nasumični first-party `HttpOnly` identifikator sa rokom od 180
dana. Server ga pretvara u HMAC ključ i u admin panel šalje samo kratku oznaku,
na primer `V-12AB34CD`. Pseudonimni profili se brišu posle 35 dana.

Lokacija je namerno gruba: država, region i grad iz Cloudflare geo-zaglavlja
pouzdanog produkcionog proxy-ja. Ne čuvaju se IP adresa, koordinate, poštanski
broj ni puni user-agent. Ako geo-zaglavlja nisu dostupna, panel prikazuje
nepoznatu lokaciju. Za lokalni trusted-proxy test može se postaviti
`RECMEC_TRUST_GEO_HEADERS=1`; taj flag ne treba uključivati kada klijent može
direktno da pošalje lažna `CF-*` zaglavlja.
