# Private online playtest deployment

Ovaj setup služi za mali privatni playtest preko interneta: javni HTTPS URL,
besplatan hosting, ali online partije može da kreira samo osoba koja zna beta
creator kod. Testeri dobijaju samo svoj invite link — ništa ne instaliraju
niti podešavaju.

Online partije se čuvaju na **Turso** (besplatna, eksterna SQLite-kompatibilna
baza preko HTTP-a), ne na lokalnom disku servera — Render-ov free tier ima
efemeran filesystem (briše se na svaki spin-down posle 15 min neaktivnosti),
pa Turso garantuje da partija preživi restart/redeploy/spin-down.

## Turso setup (uradi ovo PRE Render deploya)

1. Instaliraj Turso CLI: `curl -sSfL https://get.tur.so/install.sh | bash`
   (ili `brew install tursodatabase/tap/turso`).
2. `turso auth signup` (ili `turso auth login` ako već imaš nalog) — besplatno,
   bez kreditne kartice.
3. `turso db create slovoboj-online`
4. `turso db show slovoboj-online --url` → ovo je `TURSO_DATABASE_URL`
   (oblika `libsql://slovoboj-online-<org>.turso.io`).
5. `turso db tokens create slovoboj-online` → ovo je `TURSO_AUTH_TOKEN`.
6. (Opciono, sanity check pre unosa u Render):
   ```bash
   curl https://slovoboj-online-<org>.turso.io/v2/pipeline \
     -H "Authorization: Bearer <TURSO_AUTH_TOKEN>" \
     -d '{"requests":[{"type":"execute","stmt":{"sql":"select 1"}},{"type":"close"}]}'
   ```
   Očekuje se `results` niz sa `"type":"ok"`.

## Render setup

1. U Render dashboardu napravi novi Blueprint/Web Service iz GitHub repo-a
   `ckibunenko/slovoboj`.
2. Koristi branch `eksperimenti-sa-codex-ui-prototip`.
3. Render treba da pročita `render.yaml` iz root-a repo-a (`plan: free`, bez
   persistent diska).
4. Kada zatraži secret env vrednosti, unesi:
   - dug tajni kod za `SLOVOBOJ_ONLINE_CREATE_KEY`
   - `TURSO_DATABASE_URL` i `TURSO_AUTH_TOKEN` iz koraka iznad
5. Sačekaj prvi deploy i otvori:
   - `https://<render-service-url>/api/health`

Očekivani odgovor:

```json
{"ok": true, "service": "slovoboj"}
```

## Private beta flow

1. Otvori javni URL aplikacije.
2. U polje "Beta kod za online" unesi creator kod.
3. Klikni "Направи online партију".
4. Pošalji svakom testeru samo njegov invite link.
5. Ne deli creator kod testerima.
6. Ako zaboraviš linkove, isti creator kod unesi u "Beta kod za online" i
   klikni "Admin: online partije" da vidiš aktivne partije i ponovo kopiraš
   oba player linka.

Ko ima player invite link može da igra kao taj igrač. Ako link procuri, treba
napraviti novu partiju i poslati nove linkove.

## Smoke test

1. Otvori player 1 link u jednom browseru.
2. Otvori player 2 link u drugom browseru ili na telefonu.
3. Potvrdi da svaki link vidi različit stalak.
4. Odigraj potez kao player 1.
5. Sačekaj polling na player 2 strani i proveri da pokazuje da je player 2 na potezu.
6. Trigeruj redeploy servisa (ili sačekaj 15+ min da se free instanca uspava,
   pa ponovo otvori link da je probudi). Ponovo otvori iste linkove i potvrdi
   da je partija sačuvana — ovo dokazuje da Turso, a ne lokalni disk, drži
   state.
7. (Opciono) Privremeno unesi pogrešan `TURSO_AUTH_TOKEN` u Render i probaj
   potez — očekuje se čista poruka "Онлајн партија тренутно није доступна…"
   (503), a ne pad servera; posle testa vrati ispravan token.

## Important limitations

- Render free tier uspavljuje servis posle ~15 min neaktivnosti; prvi zahtev
  posle toga može trajati 30-60s dok se servis probudi. Ovo je očekivano —
  upozori testere da malo sačekaju pri prvom otvaranju linka posle pauze.
- Turso je eksterna mrežna zavisnost za svaku online akciju (state/preview/
  move/exchange/pass). Ako Turso ima privremeni prekid ili je mreža spora,
  akcija vraća grešku (503, srpska poruka) umesto da uspe — probaj ponovo za
  par sekundi.
- Ne skalirati na više instanci dok hot-seat mod (`HOTSEAT`) drži partiju u
  memoriji jednog procesa — hot-seat je i dalje single-instance. Online mod
  (Turso-backed) sam po sebi podnosi više instanci.
- Browser push/email notifikacije nisu deo ove verzije; obaveštenje radi samo
  dok je stranica otvorena (polling).
