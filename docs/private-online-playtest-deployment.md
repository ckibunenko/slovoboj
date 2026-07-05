# Private online playtest deployment

Ovaj setup služi za mali privatni playtest preko interneta: javni HTTPS URL,
ali online partije može da kreira samo osoba koja zna beta creator kod.
Testeri dobijaju samo svoj invite link.

## Render setup

1. U Render dashboardu napravi novi Blueprint/Web Service iz GitHub repo-a
   `ckibunenko/slovoboj`.
2. Koristi branch `eksperimenti-sa-codex`.
3. Render treba da pročita `render.yaml` iz root-a repo-a.
4. Kada zatraži secret env vrednosti, unesi dug tajni kod za
   `SLOVOBOJ_ONLINE_CREATE_KEY`.
5. Proveri da service ima persistent disk:
   - mount path: `/var/data`
   - app local dir: `/var/data/slovoboj`
   - veličina: 5 GB
6. Sačekaj prvi deploy i otvori:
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

Ko ima player invite link može da igra kao taj igrač. Ako link procuri, treba
napraviti novu partiju i poslati nove linkove.

## Smoke test

1. Otvori player 1 link u jednom browseru.
2. Otvori player 2 link u drugom browseru ili na telefonu.
3. Potvrdi da svaki link vidi različit stalak.
4. Odigraj potez kao player 1.
5. Sačekaj polling na player 2 strani i proveri da pokazuje da je player 2 na potezu.
6. Redeploy/restartuj service.
7. Ponovo otvori iste linkove i potvrdi da je partija sačuvana.

## Important limitations

- Ne skalirati service na više instanci dok online storage koristi SQLite na
  jednom persistent disku.
- Browser push/email notifikacije nisu deo ove verzije; obaveštenje radi samo
  dok je stranica otvorena.
- Persistent disk je obavezan. Bez njega Render filesystem je ephemeral i
  online partije se mogu izgubiti na redeploy/restart.
