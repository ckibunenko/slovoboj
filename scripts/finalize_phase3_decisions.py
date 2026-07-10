#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Саставља коначни фајл одлука фазе 3 из rule-based одлука + AI veto листе +
AI batch одлука.

AI veto (Fable 5, 2026-07-09) над rule_general партицијом — пун преглед свих
574 лема пре примене:
  * ктетик-regex промашаји на чистим топонимима и придевима од личних имена
    → остају AMBIGUOUS (без одлуке);
  * етноними које корпусни tagset обележава као Nc, а Правопис их пише
    великим словом (припадници народа) → PROPER_NOUN_CONFIRMED;
  * несигурни случајеви (могући таговачки шум на малим словима имена,
    непотврђена лексикализација) → остају AMBIGUOUS.

Batch одлуке се додају накнадно кроз reports/adjudication-batches/
decisions-*.json фајлове (формат: {"GENERAL": [...], "PROPER": [...],
"AMBIGUOUS": [...]}).

Употреба:
    python3 scripts/finalize_phase3_decisions.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT / "reports"
RULE_IN = REPORTS / "srlex-adjudication-rule-decisions-v1.json"
BATCH_DIR = REPORTS / "adjudication-batches"
OUT = REPORTS / "phase3-adjudication-decisions-v1.json"

# --- AI veto над rule_general (пун преглед листе, Fable 5, 2026-07-09) ---

# ктетик-regex промашаји: чисти топоними чији наставак случајно личи на
# придевски (-чка/-ска/-шка/-чко/-ско), а одговарајући стварни ктетик гласи
# другачије (Ечка→ечански…), или придеви од личних имена ван стандарда
VETO_TO_AMBIGUOUS_KTETIC = {
    "ечка", "биоска", "попучке", "присочка", "брчко", "топуско",
    "сударски", "радосавска", "воскресенски", "аврамовски", "новска",
    "пухарска",
}

# етноними/припадници народа — по Правопису велико слово → властито име
VETO_TO_PROPER = {
    "афроамериканац": "етноним (припадник народа/групе) — по Правопису велико слово; "
                      "корпусни Nc таг је артефакт малих слова на вебу",
    "келт": "етноним (припадник народа Келта) — по Правопису велико слово",
    "шоп": "етноним (припадник Шопа) — по Правопису велико слово",
}

# несигурно: могуће лексикализације без потврде у стандардним речницима,
# или таговачки шум на малим словима личних имена/топонима у srWaC-у
VETO_TO_AMBIGUOUS_SRLEX = {
    "ката", "боба", "манча", "омер", "медан", "ивање", "степање", "јањац",
    "вишњевац", "козјак", "ораховац", "осијек", "краков", "рига", "кавала",
    "тимор", "рзав", "мобил", "нес", "минт", "мастерс", "таково",
}

# белешка уз задржане ктетик-промашаје који су ипак стварне заједничке
# именице (класификација тачна, образложење коригуjемо)
NOT_KTETIC_BUT_REAL_NOUN = {
    "ушка": "именица (дем. од ухо / ушица) — regex ктетика промашио, реч стварна",
    "ћушка": "именица (шамар) — regex ктетика промашио, реч стварна",
    "звечка": "именица (играчка) — regex ктетика промашио, реч стварна",
    "треска": "именица (риба / тресак) — regex ктетика промашио, реч стварна",
    "дугоушко": "именица (дугоухо биће) — regex ктетика промашио, реч стварна",
}


def main():
    rule = json.loads(RULE_IN.read_text(encoding="utf-8"))["items"]
    all_veto = (VETO_TO_AMBIGUOUS_KTETIC | set(VETO_TO_PROPER)
                | VETO_TO_AMBIGUOUS_SRLEX)
    unknown = all_veto - {e["lemma"] for e in rule}
    if unknown:
        raise SystemExit(f"veto леме нису у rule листи: {sorted(unknown)}")

    items = []
    counts = {"rule_kept": 0, "veto_proper": 0, "veto_ambiguous": 0,
              "batch_general": 0, "batch_proper": 0, "batch_ambiguous": 0}
    for e in rule:
        lemma = e["lemma"]
        if lemma in VETO_TO_PROPER:
            items.append({"lemma": lemma, "classification": "PROPER_NOUN_CONFIRMED",
                          "note": VETO_TO_PROPER[lemma] + " [AI veto над rule_general]"})
            counts["veto_proper"] += 1
        elif lemma in VETO_TO_AMBIGUOUS_KTETIC or lemma in VETO_TO_AMBIGUOUS_SRLEX:
            counts["veto_ambiguous"] += 1  # без одлуке — остаје AMBIGUOUS
        else:
            note = NOT_KTETIC_BUT_REAL_NOUN.get(lemma, e["note"])
            items.append({"lemma": lemma, "classification": "GENERAL_WORD_CONFIRMED",
                          "note": note + " [правило + AI преглед целе листе]"})
            counts["rule_kept"] += 1

    # партиције из adjudication input-а (за PROPER_REST комплement)
    adjudication_input = json.loads(
        (REPORTS / "srlex-adjudication-input-v1.json").read_text(encoding="utf-8"))
    partition_lemmas = {}
    for it in adjudication_input["items"]:
        partition_lemmas.setdefault(it["partition"], set()).add(it["lemma"])
    batch_partition = {
        "decisions-proper-candidates.json": "proper_candidate",
        "decisions-zz-no-signal-rest.json": "no_signal",
    }

    # batch одлуке (AI адјудикација proper_candidate / no_signal партиција)
    seen = {it["lemma"] for it in items}
    # veto-ambiguous из rule слоја такође не сме бити покупљен кроз PROPER_REST
    seen_ambiguous = VETO_TO_AMBIGUOUS_KTETIC | VETO_TO_AMBIGUOUS_SRLEX
    for path in sorted(BATCH_DIR.glob("decisions-*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        explicit = set()
        for cls_key, classification, note in (
                ("GENERAL", "GENERAL_WORD_CONFIRMED",
                 "AI адјудикација (Fable 5): потврђена као општа реч"),
                ("PROPER", "PROPER_NOUN_CONFIRMED",
                 "AI адјудикација (Fable 5): властито име/бренд/скраћеница без "
                 "заједничког читања")):
            for lemma in data.get(cls_key, []):
                if lemma in seen:
                    raise SystemExit(f"дупла одлука за {lemma} ({path.name})")
                seen.add(lemma)
                explicit.add(lemma)
                items.append({"lemma": lemma, "classification": classification,
                              "note": f"{note} [{path.name}]"})
                counts[f"batch_{cls_key.lower()}"] += 1
        explicit |= set(data.get("AMBIGUOUS", []))
        seen_ambiguous |= set(data.get("AMBIGUOUS", []))
        counts["batch_ambiguous"] += len(data.get("AMBIGUOUS", []))
        if data.get("PROPER_REST"):
            partition = partition_lemmas[batch_partition[path.name]]
            rest = sorted(partition - explicit - seen - seen_ambiguous)
            for lemma in rest:
                seen.add(lemma)
                items.append({
                    "lemma": lemma, "classification": "PROPER_NOUN_CONFIRMED",
                    "note": "AI адјудикација (Fable 5): топоним/презиме/лично име "
                            "без заједничког читања (srLex Np-only, преглед целе "
                            f"партиције) [{path.name}]"})
                counts["batch_proper"] += 1
        for entry in data.get("NOTES", {}).items():
            lemma, note = entry
            for it in items:
                if it["lemma"] == lemma:
                    it["note"] = note + " [AI адјудикација]"
                    break

    OUT.write_text(json.dumps({
        "description": "Одлуке фазе 3 (AI адјудикација по одлуци корисника — "
                       "в. извршни план). Примењује се кроз "
                       "apply_homograph_decisions.py --input.",
        "counts": counts,
        "items": items,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(counts, ensure_ascii=False, indent=2))
    print(f"укупно одлука: {len(items)}")
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
