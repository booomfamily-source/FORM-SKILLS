#!/usr/bin/env python3
"""Тестове за screen_check.py. Развоен набор от автора на v3.7, не независима проверка.
Тестовете с браузър се пропускат, ако няма Playwright или Chrome; пропуснат тест не е минал тест."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
EX = HERE / "examples"


def cli(*args):
    p = subprocess.run([sys.executable, str(HERE / "screen_check.py"), *map(str, args)], capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def browser_available():
    code, out = cli(EX / "screen-good.json")
    return not (code == 2 and "CHECK_NOT_RUN" in out)


HAS_BROWSER = browser_available()

PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>
body{margin:0;background:#fff;color:#111;font:16px sans-serif}%s</style></head><body>%s</body></html>"""


def run_page(css, body, spec):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "p.html").write_text(PAGE % (css, body), encoding="utf-8")
        full = {"page": "p.html", "viewports": [[390, 844]]}
        full.update(spec)
        (tmp / "s.json").write_text(json.dumps(full), encoding="utf-8")
        code, out = cli(tmp / "s.json", tmp / "o.json")
        data = json.loads((tmp / "o.json").read_text(encoding="utf-8")) if (tmp / "o.json").exists() else None
        return code, out, data


class SpecValidation(unittest.TestCase):
    def bad(self, spec, needle, raw=None):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "s.json"
            f.write_text(raw if raw is not None else json.dumps(spec), encoding="utf-8")
            code, out = cli(f)
        self.assertEqual(code, 2, out)
        self.assertIn("CHECK_NOT_RUN", out)
        self.assertNotIn("Traceback", out)
        self.assertIn(needle, out)

    def test_not_json(self):
        self.bad(None, "JSON", raw="{")

    def test_page_and_url(self):
        self.bad({"page": "a.html", "url": "https://example.com", "viewports": [[390, 844]]}, "точно едно")

    def test_remote_http_refused(self):
        self.bad({"url": "http://example.com", "viewports": [[390, 844]]}, "локален http")

    def test_bad_viewport(self):
        self.bad({"page": "a.html", "viewports": [[0, 844]]}, "viewports")

    def test_unknown_limit(self):
        self.bad({"page": "a.html", "viewports": [[390, 844]], "limits": {"beauty": 10}}, "непозната граница")

    def test_negative_limit(self):
        self.bad({"page": "a.html", "viewports": [[390, 844]], "limits": {"min_text_px": -1}}, "неотрицателно")

    def test_accent_limit_without_accent(self):
        self.bad({"page": "a.html", "viewports": [[390, 844]], "limits": {"max_accent_uses": 1}}, "иска spec.accent")

    def test_missing_page(self):
        self.bad({"page": "няма.html", "viewports": [[390, 844]]}, "не съществува")


@unittest.skipUnless(HAS_BROWSER, "няма Playwright или браузър: измерванията не са изпълнени")
class Measurements(unittest.TestCase):
    def test_good_example_passes(self):
        code, out = cli(EX / "screen-good.json")
        self.assertEqual(code, 0, out)
        self.assertIn("CHECKS_PASS", out)

    def test_bad_example_rejected(self):
        code, out = cli(EX / "screen-bad.json")
        self.assertEqual(code, 2, out)
        for needle in ("преливане", "под 44 px", "нисък контраст", "различни размера", "акцентът", "съвпада с 3", "анимации"):
            self.assertIn(needle, out)

    def test_contrast_value(self):
        # #767676 върху бяло е 4.54:1 по формулата на WCAG.
        code, out, d = run_page("p{color:#767676}", "<p>Текст</p>", {"primary": "p"})
        self.assertEqual(code, 0, out)
        self.assertAlmostEqual(d["views"][0]["min_contrast"], 4.54, places=2)

    def test_contrast_just_below(self):
        code, out, _ = run_page("p{color:#777777}", "<p>Текст</p>", {"primary": "p"})
        self.assertEqual(code, 2, out)
        self.assertIn("нисък контраст", out)

    def test_large_text_uses_3(self):
        code, out, _ = run_page("p{color:#949494;font-size:24px}", "<p>Текст</p>", {"primary": "p"})
        self.assertEqual(code, 0, out)

    def test_semi_transparent_text_is_composited(self):
        code, out, d = run_page("p{color:rgba(0,0,0,0.3)}", "<p>Текст</p>", {"primary": "p"})
        self.assertEqual(code, 2, out)
        self.assertLess(d["views"][0]["min_contrast"], 2.5)

    def test_gradient_background_is_unknown(self):
        code, out, d = run_page("div{background-image:linear-gradient(#000,#fff);color:#fff}", "<div id='x'>Текст</div>", {"primary": "#x"})
        self.assertEqual(code, 1, out)
        self.assertEqual(d["views"][0]["unknown_contrast"], 1)
        self.assertIn("SCREEN_INCOMPLETE", out)

    def test_target_43_fails_44_passes(self):
        code, out, _ = run_page("button{width:43px;height:44px;padding:0;border:0}", "<button id='b'>A</button>", {"primary": "#b"})
        self.assertEqual(code, 2, out)
        code, out, _ = run_page("button{width:44px;height:44px;padding:0;border:0}", "<button id='b'>A</button>", {"primary": "#b"})
        self.assertEqual(code, 0, out)

    def test_hidden_elements_ignored(self):
        code, out, d = run_page("button{width:60px;height:60px;border:0}.h{display:none}",
                                "<button id='b'>A</button><button class='h' style='width:5px'>B</button><p class='h' style='font-size:4px'>x</p>",
                                {"primary": "#b"})
        self.assertEqual(code, 0, out)
        self.assertEqual(d["views"][0]["actions_total"], 1)

    def test_overflow_detected(self):
        code, out, d = run_page("div{width:600px}", "<div id='x'>Текст</div>", {"primary": "#x"})
        self.assertEqual(code, 2, out)
        self.assertEqual(d["views"][0]["overflow_px"], 210)

    def test_primary_below_first_screen(self):
        code, out, _ = run_page("div{height:2000px}button{width:60px;height:60px;border:0}", "<div></div><button id='b'>A</button>", {"primary": "#b"})
        self.assertEqual(code, 2, out)
        self.assertIn("не е на първия екран", out)

    def test_no_primary_is_incomplete(self):
        code, out, _ = run_page("", "<p>Текст</p>", {})
        self.assertEqual(code, 1, out)
        self.assertIn("йерархията не е проверена", out)

    def test_primary_share(self):
        code, out, d = run_page("button{width:195px;height:211px;border:0;padding:0}", "<button id='b'>A</button>",
                                {"primary": "#b", "limits": {"min_primary_share": 0.2}})
        self.assertAlmostEqual(d["views"][0]["primary"]["share"], 0.125, places=3)
        self.assertEqual(code, 2, out)

    def test_accent_count(self):
        code, out, d = run_page("b{color:#ff0000}i{background:#ff0000}u{color:#ff0000}",
                                "<p id='x'>Текст <b>едно</b> <i>две</i> <u></u></p>",
                                {"primary": "#x", "accent": "#ff0000", "limits": {"max_accent_uses": 2, "min_contrast": 0}})
        self.assertEqual(d["views"][0]["accent_uses"], 2, out)
        self.assertEqual(code, 0, out)

    def test_reduced_motion_respected(self):
        css = "@keyframes s{to{opacity:.5}}p{animation:s 1s infinite}@media (prefers-reduced-motion:reduce){p{animation:none}}"
        code, out, _ = run_page(css, "<p id='x'>Текст</p>", {"primary": "#x"})
        self.assertEqual(code, 0, out)

    def test_reduced_motion_ignored(self):
        code, out, _ = run_page("@keyframes s{to{opacity:.5}}p{animation:s 1s infinite}", "<p id='x'>Текст</p>", {"primary": "#x"})
        self.assertEqual(code, 2, out)
        self.assertIn("prefers-reduced-motion", out)


if __name__ == "__main__":
    unittest.main()
