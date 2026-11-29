#!/usr/bin/env python3
"""Тестове за brief_check.py. Развоен набор от автора на v3.7, не независима проверка."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent

GOOD = {
    "domain": "object",
    "intent": {"sentence": "Лампата свети върху книгата, без да се вижда източникът",
               "refusals": ["Няма видима крушка от мястото на читателя", "Няма втори ключ"]},
    "real_state": {"exists": True, "files": ["now.png"]},
    "rules": [
        {"id": "R1", "text": "Един акцент", "check": "броене в чертежа", "status": "PASS", "evidence": "draw.svg"},
        {"id": "R2", "text": "Без гланц", "status": "WAIVED", "waived_by": "Иван Петров", "reason": "основата е стъкло"},
        {"id": "R3", "text": "Правило за екран", "status": "NOT_APPLICABLE", "reason": "няма екран"}],
    "references": [
        {"name": "Настолна лампа с рамо", "field": "осветление", "take": "рамото", "leave": "пружините"},
        {"name": "Нотен пулт", "field": "музика", "take": "наклона", "leave": "стойката"},
        {"name": "Чертожна линия", "field": "инструменти", "take": "тънкия ръб", "leave": "скалата"}],
    "anchor": {"what": "Скритият източник", "reaction_by": "Мария Георгиева", "kept": True, "file": "draw.svg"},
    "claims": [
        {"id": "C1", "text": "Сечението се сумира", "level": "CHECKED", "tool": "section_check.py", "evidence": ["out.txt"]},
        {"id": "C2", "text": "Чертеж от числата", "level": "GEOMETRY", "evidence": ["draw.svg"]},
        {"id": "C3", "text": "Гледан от човек", "level": "HUMAN REVIEW", "evidence": ["draw.svg"], "reviewer": "Мария Георгиева", "date": "2026-11-29"}],
    "intent_check": {"result": "MATCH", "file": "draw.svg", "refusals": [
        {"refusal": "Няма видима крушка от мястото на читателя", "status": "KEPT"},
        {"refusal": "Няма втори ключ", "status": "KEPT"}]},
    "unfinished": [
        {"place": "Дъно", "status": "SOLVED", "file": "draw.svg"},
        {"place": "Опаковка", "status": "OUT_OF_SCOPE", "decided_by": "Иван Петров"}],
}


def run(doc, files=("now.png", "draw.svg", "out.txt"), raw=None):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for f in files:
            (tmp / f).write_text("x", encoding="utf-8")
        (tmp / "brief.json").write_text(raw if raw is not None else json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        p = subprocess.run([sys.executable, str(HERE / "brief_check.py"), str(tmp / "brief.json")],
                           capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr


def edit(fn):
    d = copy.deepcopy(GOOD)
    fn(d)
    return d


class BriefCheck(unittest.TestCase):
    def expect(self, doc, code, needle=None, **kw):
        got, out = run(doc, **kw)
        self.assertEqual(got, code, out)
        self.assertNotIn("Traceback", out)
        if needle:
            self.assertIn(needle, out)

    def test_good_passes(self):
        self.expect(GOOD, 0, "CHECKS_PASS")

    def test_not_json(self):
        self.expect(None, 2, "REJECTED", raw="{")

    def test_not_object(self):
        self.expect([], 2, "REJECTED")

    def test_two_sentences(self):
        self.expect(edit(lambda d: d["intent"].update(sentence="Свети. И е красива.")), 2, "едно изречение")

    def test_long_intent(self):
        self.expect(edit(lambda d: d["intent"].update(sentence=" ".join(["дума"] * 41))), 2, "границата")

    def test_generic_word_only_warns(self):
        self.expect(edit(lambda d: d["intent"].update(sentence="Чиста и модерна лампа за книгата")), 0, "виж")

    def test_one_refusal_incomplete(self):
        def f(d):
            d["intent"]["refusals"] = d["intent"]["refusals"][:1]
            d["intent_check"]["refusals"] = d["intent_check"]["refusals"][:1]
        self.expect(edit(f), 1, "поне два отказа")

    def test_real_state_missing_file(self):
        self.expect(GOOD, 2, "не съществува", files=("draw.svg", "out.txt"))

    def test_real_state_absent_needs_note(self):
        self.expect(edit(lambda d: d.update(real_state={"exists": False})), 1, "note")

    def test_path_outside_project(self):
        self.expect(edit(lambda d: d["real_state"].update(files=["../../etc/passwd"])), 2, "извън папката")

    def test_rule_fail_rejects(self):
        self.expect(edit(lambda d: d["rules"][0].update(status="FAIL")), 2, "нарушено")

    def test_rule_unknown_incomplete(self):
        self.expect(edit(lambda d: d["rules"].__setitem__(0, {"id": "R1", "text": "Един акцент", "status": "UNKNOWN"})), 1, "UNKNOWN")

    def test_rule_pass_without_check(self):
        self.expect(edit(lambda d: d["rules"][0].pop("check")), 2, "PASS без начин на проверка")

    def test_rule_waived_by_model(self):
        self.expect(edit(lambda d: d["rules"][1].update(waived_by="Claude")), 2, "име на човек")

    def test_rules_missing_incomplete(self):
        self.expect(edit(lambda d: d.pop("rules")), 1, "rules_none")

    def test_rules_none_with_rules_contradiction(self):
        self.expect(edit(lambda d: d.update(rules_none=True)), 2, "rules_none е true")

    def test_duplicate_rule_id(self):
        self.expect(edit(lambda d: d["rules"][1].update(id="R1")), 2, "повторен id")

    def test_references_one_field(self):
        def f(d):
            for x in d["references"]:
                x["field"] = "осветление"
        self.expect(edit(f), 1, "една област")

    def test_references_two_items(self):
        self.expect(edit(lambda d: d["references"].pop()), 1, "поне три")

    def test_reference_without_leave(self):
        self.expect(edit(lambda d: d["references"][0].pop("leave")), 2, "take и leave")

    def test_anchor_reaction_by_model(self):
        self.expect(edit(lambda d: d["anchor"].update(reaction_by="GPT-5")), 2, "не е човек")

    def test_anchor_reaction_none_warns(self):
        self.expect(edit(lambda d: d["anchor"].update(reaction_by="none")), 0, "няма реакция от човек")

    def test_anchor_dropped_without_reason(self):
        self.expect(edit(lambda d: d["anchor"].update(kept=False)), 2, "reason и replaced_by")

    def test_anchor_dropped_with_reason(self):
        self.expect(edit(lambda d: d["anchor"].update(kept=False, reason="пречи на ключа", replaced_by="наклонът")), 0)

    def test_human_review_by_model(self):
        self.expect(edit(lambda d: d["claims"][2].update(reviewer="Codex")), 2, "само от назован човек")

    def test_human_review_without_date(self):
        self.expect(edit(lambda d: d["claims"][2].pop("date")), 2, "ГГГГ-ММ-ДД")

    def test_physical_without_measurement(self):
        self.expect(edit(lambda d: d["claims"][2].update(level="PHYSICAL")), 2, "measurement")

    def test_checked_without_tool(self):
        self.expect(edit(lambda d: d["claims"][0].pop("tool")), 2, "CHECKED иска tool")

    def test_geometry_without_file(self):
        self.expect(edit(lambda d: d["claims"][1].update(evidence=[])), 2, "поне един файл")

    def test_unknown_level(self):
        self.expect(edit(lambda d: d["claims"][0].update(level="VERIFIED")), 2, "нивото е едно от")

    def test_lowest_level_reported(self):
        d = edit(lambda d: d["claims"].append({"id": "C4", "text": "Удобна е", "level": "CONCEPT"}))
        self.expect(d, 0, "Най-ниско ниво сред твърденията: CONCEPT")

    def test_intent_mismatch(self):
        self.expect(edit(lambda d: d["intent_check"].update(result="MISMATCH")), 2, "не съвпада с намерението")

    def test_refusal_broken(self):
        self.expect(edit(lambda d: d["intent_check"]["refusals"][0].update(status="BROKEN")), 2, "е нарушен")

    def test_match_with_unknown_refusal(self):
        self.expect(edit(lambda d: d["intent_check"]["refusals"][0].update(status="UNKNOWN")), 2, "не всички откази са KEPT")

    def test_refusal_not_checked(self):
        self.expect(edit(lambda d: d["intent_check"]["refusals"].pop()), 1, "не е проверен")

    def test_unfinished_open(self):
        self.expect(edit(lambda d: d["unfinished"][0].update(status="OPEN")), 1, "OPEN")

    def test_out_of_scope_by_model(self):
        self.expect(edit(lambda d: d["unfinished"][1].update(decided_by="модел")), 2, "име на човек")

    def test_unfinished_empty(self):
        self.expect(edit(lambda d: d.update(unfinished=[])), 1, "празен")

    def test_form04_example_is_incomplete(self):
        p = subprocess.run([sys.executable, str(HERE / "brief_check.py"), str(HERE / "examples" / "brief-form04.json")],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("BRIEF_INCOMPLETE", p.stdout)


if __name__ == "__main__":
    unittest.main()
