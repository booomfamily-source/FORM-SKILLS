#!/usr/bin/env python3
"""FORM SKILLS v3.7 candidate - brief_check.py

Проверява записите на ядрото (К0-К6) във файла brief.json.

Употреба:  python3 brief_check.py brief.json

Три изхода, които не се смесват:
  REJECTED          (код 2)  записът е невалиден или си противоречи
  BRIEF_INCOMPLETE  (код 1)  записът е валиден, но нещо още липсва или е UNKNOWN
  CHECKS_PASS       (код 0)  записите съществуват и не си противоречат

Какво НЕ прави: не преценява дали намерението е добро, дали еталоните са
подходящи или дали формата е хубава. Проверява само, че казаното е записано,
че посочените файлове съществуват и че никое твърдение не носи ниво на
доказателство, което не му се полага. CHECKS_PASS не е оценка на дизайна.
"""
import json
import re
import sys
from pathlib import Path

LEVELS = ("CONCEPT", "GEOMETRY", "CHECKED", "HUMAN REVIEW", "PHYSICAL")
RULE_STATUS = ("PASS", "FAIL", "UNKNOWN", "NOT_APPLICABLE", "WAIVED")
DOMAINS = ("object", "screen", "both")
PLACE_STATUS = ("SOLVED", "OPEN", "OUT_OF_SCOPE")
REFUSAL_STATUS = ("KEPT", "BROKEN", "UNKNOWN")
INTENT_RESULT = ("MATCH", "MISMATCH", "UNKNOWN")
MAX_INTENT_WORDS = 40
# Думи, които сами не описват намерение. Само предупреждение, не статус.
GENERIC = ("модерен", "модерна", "модерно", "чист", "чиста", "чисто", "минималистич",
           "премиум", "елегант", "красив", "стилен", "стилна", "иновативен", "иновативна")
# Имена, които не са човек. HUMAN REVIEW и PHYSICAL се дават само от човек.
NOT_HUMAN = ("claude", "gpt", "chatgpt", "codex", "gemini", "copilot", "llm", "model",
             "модел", "ai", "ии", "assistant", "асистент", "bot", "бот", "none", "няма")


def is_text(value):
    return isinstance(value, str) and bool(value.strip())


def looks_not_human(name):
    words = re.findall(r"[a-zа-я0-9]+", name.lower())
    return any(w in NOT_HUMAN for w in words) or any(w.startswith(("gpt", "claude")) for w in words)


def sentence_count(text):
    parts = [p for p in re.split(r"[.!?]+(?:\s+|$)", text.strip()) if p.strip()]
    return len(parts)


class Report:
    def __init__(self, base):
        self.base = base
        self.rejected = []
        self.incomplete = []
        self.warnings = []
        self.ok = []

    def file_state(self, rel):
        """'ok', 'missing' или 'outside' за път спрямо папката на брифа."""
        if not is_text(rel):
            return "missing"
        p = Path(rel)
        if p.is_absolute():
            return "outside"
        full = (self.base / p).resolve()
        try:
            full.relative_to(self.base)
        except ValueError:
            return "outside"
        return "ok" if full.is_file() else "missing"

    def need_file(self, rel, label, hard=True):
        state = self.file_state(rel)
        if state == "ok":
            return True
        msg = "%s: файлът %r %s" % (label, rel, "е извън папката на проекта" if state == "outside" else "не съществува")
        (self.rejected if hard or state == "outside" else self.incomplete).append(msg)
        return False


def check(doc, base):
    r = Report(base)
    if not isinstance(doc, dict):
        r.rejected.append("brief: нужен е JSON object")
        return r

    if doc.get("domain") not in DOMAINS:
        r.rejected.append("domain: нужно е едно от %s" % ", ".join(DOMAINS))

    # К0 намерение
    intent = doc.get("intent")
    refusals = []
    if not isinstance(intent, dict):
        r.incomplete.append("К0 intent: липсва")
    else:
        s = intent.get("sentence")
        if not is_text(s):
            r.incomplete.append("К0 intent.sentence: липсва")
        else:
            n = sentence_count(s)
            words = len(s.split())
            if n != 1:
                r.rejected.append("К0 intent.sentence: намерението е едно изречение, а тук са %d" % n)
            elif words > MAX_INTENT_WORDS:
                r.rejected.append("К0 intent.sentence: %d думи; границата е %d" % (words, MAX_INTENT_WORDS))
            else:
                r.ok.append("К0 намерение: едно изречение, %d думи" % words)
            hits = sorted({g for g in GENERIC if g in s.lower()})
            if hits:
                r.warnings.append("К0: думи, които важат за всеки предмет (%s). Провери дали изречението казва нещо само за този." % ", ".join(hits))
        raw = intent.get("refusals")
        if raw is not None and not isinstance(raw, list):
            r.rejected.append("К0 intent.refusals: нужен е списък")
        else:
            refusals = [x for x in (raw or []) if is_text(x)]
            if raw and len(refusals) != len(raw):
                r.rejected.append("К0 intent.refusals: всеки отказ е непразен текст")
            if len(set(refusals)) != len(refusals):
                r.rejected.append("К0 intent.refusals: повторен отказ")
            if len(refusals) < 2:
                r.incomplete.append("К0 intent.refusals: нужни са поне два отказа, има %d" % len(refusals))
            else:
                r.ok.append("К0 откази: %d" % len(refusals))

    # К1 действително състояние
    rs = doc.get("real_state")
    if not isinstance(rs, dict) or not isinstance(rs.get("exists"), bool):
        r.incomplete.append("К1 real_state: липсва или exists не е true/false")
    elif rs["exists"]:
        files = rs.get("files")
        if not isinstance(files, list) or not files:
            r.incomplete.append("К1 real_state: предметът съществува, но няма файл с действителното състояние")
        elif all([r.need_file(f, "К1 real_state") for f in files]):
            r.ok.append("К1 действително състояние: %d файла" % len(files))
    else:
        if is_text(rs.get("note")):
            r.ok.append("К1 записано е, че предметът не съществува")
        else:
            r.incomplete.append("К1 real_state: exists=false иска note защо")

    # К2 правила на проекта
    rules = doc.get("rules")
    if rules is None:
        if doc.get("rules_none") is True:
            r.ok.append("К2 записано е, че проектът няма собствени правила")
        else:
            r.incomplete.append("К2 rules: липсва регистър; ако проектът няма правила, запиши rules_none: true")
    elif not isinstance(rules, list) or not all(isinstance(x, dict) for x in rules):
        r.rejected.append("К2 rules: нужен е списък от objects")
    else:
        if doc.get("rules_none") is True and rules:
            r.rejected.append("К2: rules_none е true, а има записани правила")
        ids = [x.get("id") for x in rules]
        if any(not is_text(i) for i in ids):
            r.rejected.append("К2 rules: всяко правило има id")
        elif len(set(ids)) != len(ids):
            r.rejected.append("К2 rules: повторен id")
        counts = dict.fromkeys(RULE_STATUS, 0)
        for x in rules:
            rid = x.get("id") if is_text(x.get("id")) else "?"
            st = x.get("status")
            if not is_text(x.get("text")):
                r.rejected.append("К2 %s: липсва текст на правилото" % rid)
            if st not in RULE_STATUS:
                r.rejected.append("К2 %s: статусът е едно от %s" % (rid, ", ".join(RULE_STATUS)))
                continue
            counts[st] += 1
            if st == "FAIL":
                r.rejected.append("К2 %s: правилото е нарушено (FAIL)" % rid)
            elif st == "UNKNOWN":
                r.incomplete.append("К2 %s: UNKNOWN" % rid)
            elif st == "PASS":
                if not is_text(x.get("check")):
                    r.rejected.append("К2 %s: PASS без начин на проверка" % rid)
                r.need_file(x.get("evidence"), "К2 %s PASS" % rid)
            elif st == "WAIVED":
                who = x.get("waived_by")
                if not is_text(who) or looks_not_human(who):
                    r.rejected.append("К2 %s: WAIVED иска waived_by с име на човек" % rid)
                if not is_text(x.get("reason")):
                    r.rejected.append("К2 %s: WAIVED иска причина" % rid)
            elif st == "NOT_APPLICABLE" and not is_text(x.get("reason")):
                r.rejected.append("К2 %s: NOT_APPLICABLE иска причина" % rid)
        if rules:
            r.ok.append("К2 правила: " + ", ".join("%s %d" % (k, v) for k, v in counts.items() if v))

    # К3 еталони
    refs = doc.get("references")
    if refs is None:
        r.incomplete.append("К3 references: липсва")
    elif not isinstance(refs, list) or not all(isinstance(x, dict) for x in refs):
        r.rejected.append("К3 references: нужен е списък от objects")
    else:
        bad = [x for x in refs if not all(is_text(x.get(k)) for k in ("name", "field", "take", "leave"))]
        if bad:
            r.rejected.append("К3 references: всеки еталон има name, field, take и leave (%d нямат)" % len(bad))
        fields = {x["field"].strip().lower() for x in refs if is_text(x.get("field"))}
        if len(refs) < 3:
            r.incomplete.append("К3 references: нужни са поне три, има %d" % len(refs))
        elif len(fields) < 2:
            r.incomplete.append("К3 references: всички еталони са от една област (%s)" % ", ".join(sorted(fields)))
        elif not bad:
            r.ok.append("К3 еталони: %d от %d области" % (len(refs), len(fields)))

    # К4 котва
    a = doc.get("anchor")
    if not isinstance(a, dict) or not is_text(a.get("what")):
        r.incomplete.append("К4 anchor: липсва what")
    else:
        by = a.get("reaction_by")
        if not is_text(by):
            r.incomplete.append("К4 anchor.reaction_by: име на човек или \"none\"")
        elif by.strip().lower() in ("none", "няма"):
            r.warnings.append("К4: няма реакция от човек; котвата е избор на автора на записа, не наблюдение")
        elif looks_not_human(by):
            r.rejected.append("К4 anchor.reaction_by: %r не е човек; запиши \"none\"" % by)
        kept = a.get("kept")
        if not isinstance(kept, bool):
            r.incomplete.append("К4 anchor.kept: true или false")
        elif kept:
            if a.get("file") is None:
                r.incomplete.append("К4 anchor: kept=true иска файл, в който котвата се вижда")
            elif r.need_file(a.get("file"), "К4 anchor"):
                r.ok.append("К4 котва: пазена, с файл")
        else:
            if is_text(a.get("reason")) and is_text(a.get("replaced_by")):
                r.ok.append("К4 котва: отказана с причина и заместител")
            else:
                r.rejected.append("К4 anchor: kept=false иска reason и replaced_by")

    # К5 нива на доказателство
    claims = doc.get("claims")
    lowest = None
    if claims is None or claims == []:
        r.incomplete.append("К5 claims: няма нито едно твърдение с ниво")
    elif not isinstance(claims, list) or not all(isinstance(x, dict) for x in claims):
        r.rejected.append("К5 claims: нужен е списък от objects")
    else:
        ids = [x.get("id") for x in claims]
        if any(not is_text(i) for i in ids):
            r.rejected.append("К5 claims: всяко твърдение има id")
        elif len(set(ids)) != len(ids):
            r.rejected.append("К5 claims: повторен id")
        tally = dict.fromkeys(LEVELS, 0)
        for x in claims:
            cid = x.get("id") if is_text(x.get("id")) else "?"
            lvl = x.get("level")
            if not is_text(x.get("text")):
                r.rejected.append("К5 %s: липсва текст" % cid)
            if lvl not in LEVELS:
                r.rejected.append("К5 %s: нивото е едно от %s" % (cid, ", ".join(LEVELS)))
                continue
            tally[lvl] += 1
            rank = LEVELS.index(lvl)
            lowest = rank if lowest is None else min(lowest, rank)
            ev = x.get("evidence")
            if rank >= 1:
                if not isinstance(ev, list) or not ev:
                    r.rejected.append("К5 %s: ниво %s иска поне един файл в evidence" % (cid, lvl))
                else:
                    for f in ev:
                        r.need_file(f, "К5 %s %s" % (cid, lvl))
            if lvl == "CHECKED" and not is_text(x.get("tool")):
                r.rejected.append("К5 %s: CHECKED иска tool (кой скрипт е изпълнен)" % cid)
            if rank >= 3:
                who = x.get("reviewer")
                if not is_text(who) or looks_not_human(who):
                    r.rejected.append("К5 %s: %s се дава само от назован човек (reviewer)" % (cid, lvl))
                if not is_text(x.get("date")) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", x.get("date", "")):
                    r.rejected.append("К5 %s: %s иска date във вид ГГГГ-ММ-ДД" % (cid, lvl))
            if lvl == "PHYSICAL" and not is_text(x.get("measurement")):
                r.rejected.append("К5 %s: PHYSICAL иска measurement (какво е измерено и с какво)" % cid)
        r.ok.append("К5 твърдения: " + ", ".join("%s %d" % (k, v) for k, v in tally.items() if v))

    # К6 формата срещу намерението
    ic = doc.get("intent_check")
    if not isinstance(ic, dict) or ic.get("result") not in INTENT_RESULT:
        r.incomplete.append("К6 intent_check: липсва или result не е едно от %s" % ", ".join(INTENT_RESULT))
    else:
        res = ic["result"]
        if res == "MISMATCH":
            r.rejected.append("К6: формата не съвпада с намерението; върни се към компоновката")
        elif res == "UNKNOWN":
            r.incomplete.append("К6 intent_check: UNKNOWN")
        else:
            r.need_file(ic.get("file"), "К6 intent_check MATCH")
        rows = ic.get("refusals")
        if not isinstance(rows, list) or not all(isinstance(x, dict) for x in rows):
            r.incomplete.append("К6 intent_check.refusals: липсва проверка на отказите")
        else:
            seen = {}
            for x in rows:
                if x.get("status") not in REFUSAL_STATUS or not is_text(x.get("refusal")):
                    r.rejected.append("К6 intent_check.refusals: всеки ред има refusal и status от %s" % ", ".join(REFUSAL_STATUS))
                    continue
                seen[x["refusal"]] = x["status"]
            for ref in refusals:
                st = seen.get(ref)
                if st is None:
                    r.incomplete.append("К6: отказът %r не е проверен" % ref)
                elif st == "BROKEN":
                    r.rejected.append("К6: отказът %r е нарушен" % ref)
                elif st == "UNKNOWN":
                    r.incomplete.append("К6: отказът %r е UNKNOWN" % ref)
            extra = [k for k in seen if k not in refusals]
            if extra:
                r.rejected.append("К6: проверен е отказ, който не е в К0 (%s)" % "; ".join(extra))
            if res == "MATCH" and any(v != "KEPT" for v in seen.values()):
                r.rejected.append("К6: result е MATCH, а не всички откази са KEPT")

    # Умение 12: списък на недовършеното
    un = doc.get("unfinished")
    if un is None:
        r.incomplete.append("unfinished: липсва списък на скритите места (умение 12)")
    elif not isinstance(un, list) or not all(isinstance(x, dict) for x in un):
        r.rejected.append("unfinished: нужен е списък от objects")
    else:
        opened = 0
        for x in un:
            if not is_text(x.get("place")) or x.get("status") not in PLACE_STATUS:
                r.rejected.append("unfinished: всеки ред има place и status от %s" % ", ".join(PLACE_STATUS))
                continue
            if x["status"] == "OPEN":
                opened += 1
                r.incomplete.append("unfinished: %s е OPEN" % x["place"])
            elif x["status"] == "OUT_OF_SCOPE":
                who = x.get("decided_by")
                if not is_text(who) or looks_not_human(who):
                    r.rejected.append("unfinished: %s е OUT_OF_SCOPE без decided_by с име на човек" % x["place"])
            elif x["status"] == "SOLVED":
                r.need_file(x.get("file"), "unfinished %s SOLVED" % x["place"])
        if not un:
            r.incomplete.append("unfinished: списъкът е празен; изброй поне дъно, гръб и вътрешност, или еквивалента им за екран")
        else:
            r.ok.append("недовършено: %d места, %d отворени" % (len(un), opened))

    r.lowest = None if lowest is None else LEVELS[lowest]
    return r


def main(argv):
    if len(argv) != 2:
        print("Употреба: python3 brief_check.py brief.json")
        return 2
    path = Path(argv[1])
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        print("REJECTED\n  - файлът не се чете като JSON: %s" % exc)
        return 2
    r = check(doc, path.resolve().parent)
    print("FORM SKILLS v3.7 · brief_check · %s" % path.name)
    for line in r.ok:
        print("  ok   " + line)
    for line in r.warnings:
        print("  виж  " + line)
    for line in r.incomplete:
        print("  липс " + line)
    for line in r.rejected:
        print("  ОТХВ " + line)
    if getattr(r, "lowest", None):
        print("  Най-ниско ниво сред твърденията: %s. Проектът като цяло не носи по-високо." % r.lowest)
    if r.rejected:
        print("REJECTED")
        return 2
    if r.incomplete:
        print("BRIEF_INCOMPLETE")
        return 1
    print("CHECKS_PASS (записите съществуват и не си противоречат; това не е оценка на дизайна)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
