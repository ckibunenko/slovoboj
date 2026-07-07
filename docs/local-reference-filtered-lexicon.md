# Local reference-filtered lexicon

Profile: `local-reference-filtered-v1`

This is a private, local-only development profile. When present, the web app
uses its SQLite index as the local implementation of the public `standard`
profile. It is not a committed public dictionary and it must not be
redistributed.

## Why this profile exists

The public game lexicon is built from the committed open Hunspell pipeline and
documented overrides. A local reference OCR/text extract can still be useful as
a quality signal when deciding whether a suspicious word should remain playable.

This profile uses that local reference signal to build a stricter private
lexicon for local `standard` testing:

- source morphology still comes from the existing Hunspell pipeline;
- existing removals, proper-noun decisions, unresolved homographs, and vulgar
  lemmas stay excluded;
- a generated game form is kept when its source lemma appears in the local
  reference token index;
- in the default `lemma-or-form` mode, exact generated forms found in the local
  token index are also kept.

## Licensing boundary

Changing the profile name does not create distribution rights in the reference
source. Generated artifacts are written only under `.local/`, which is ignored
by git. Do not commit the OCR text, token cache, generated word list, generated
SQLite index, or manifest.

The neutral profile name avoids implying endorsement or publication of a
third-party dictionary:

```text
local-reference-filtered-v1
```

## Build

Place the private text extract at:

```bash
.local/reference-lexicon/reference.txt
```

or point to a local PDF:

```bash
SLOVOBOJ_REFERENCE_LEXICON_PDF=/path/to/local.pdf rtk python3 scripts/build_local_reference_lexicon.py
```

The output is:

```text
.local/lexicon/local-reference-filtered-v1/
  accepted-reference-filtered-v1.txt.gz
  lexicon.sqlite
  manifest.json
  README.md
```

## Use

The web server reads this profile automatically as `standard` when the SQLite
index exists. Do not replace `data/lexicon/processed/lexicon-v1.sqlite` unless
the experiment is explicitly local and temporary.
