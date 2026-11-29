#!/usr/bin/env python3
"""FORM SKILLS v3.7 candidate - screen_check.py

Измерва страница, която вече съществува като код. Не оценява изображения и
не оценява красота. Мери това, което браузърът действително е построил.

Употреба:  python3 screen_check.py spec.json [out.json]

spec.json:
{
  "page": "page.html",                 път спрямо spec-а (или "url": "http://localhost:..."),
  "viewports": [[390, 844], [1440, 900]],
  "primary": "#main-action",           CSS селектор на едната водеща задача (К0/йерархия)
  "actions": "a,button,...",           по желание: кое се брои за действие
  "accent": "#c8a24a",                 по желание: акцентният цвят на проекта
  "limits": {                          границите идват от правилата на проекта
    "min_target_px": 44, "min_text_px": 12, "min_contrast": 4.5,
    "max_font_sizes": 6, "max_accent_uses": 3,
    "max_first_screen_actions": 5, "min_primary_share": 0.02
  }
}

Изходи:
  SCREEN_REJECTED    (код 2)  измерена стойност нарушава зададена граница
  CHECK_NOT_RUN      (код 2)  няма браузър или страницата не се зарежда; това не е отхвърляне
  SCREEN_INCOMPLETE  (код 1)  нещо не може да се измери (контраст върху изображение, липсва primary)
  CHECKS_PASS        (код 0)  измереното е в зададените граници

Стойностите по подразбиране (44 px, 12 px, 4.5:1) са наследени настройки от
разпространени насоки за достъпност, не правила на твоя проект. Задай своите.
CHECKS_PASS не казва, че екранът е добър, а че не нарушава изброените мерки.
"""
import json
import os
import sys
from pathlib import Path

DEFAULT_ACTIONS = "a[href],button,input:not([type=hidden]),select,textarea,[role=button],[role=link],[tabindex]:not([tabindex='-1'])"
DEFAULT_LIMITS = {"min_target_px": 44, "min_text_px": 12, "min_contrast": 4.5}
KNOWN_LIMITS = ("min_target_px", "min_text_px", "min_contrast", "max_font_sizes",
                "max_accent_uses", "max_first_screen_actions", "min_primary_share")

MEASURE_JS = r"""
(cfg) => {
  const vw = window.innerWidth, vh = window.innerHeight;
  const parse = (c) => {
    const m = c && c.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(/[,\s\/]+/).filter(Boolean).map(Number);
    return {r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1};
  };
  const visible = (el) => {
    const cs = getComputedStyle(el), r = el.getBoundingClientRect();
    if (cs.display === 'none' || cs.visibility !== 'visible' || Number(cs.opacity) === 0) return false;
    if (r.width <= 0 || r.height <= 0) return false;
    for (let p = el.parentElement; p; p = p.parentElement) {
      const ps = getComputedStyle(p);
      if (ps.display === 'none' || Number(ps.opacity) === 0) return false;
    }
    return true;
  };
  const inFirst = (r) => r.top < vh && r.bottom > 0 && r.left < vw && r.right > 0;
  const lum = (c) => {
    const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
  };
  const over = (top, under) => ({
    r: top.r * top.a + under.r * (1 - top.a), g: top.g * top.a + under.g * (1 - top.a),
    b: top.b * top.a + under.b * (1 - top.a), a: 1});
  // Ефективен фон: наслагва полупрозрачните слоеве нагоре до непрозрачен цвят.
  // Изображение или градиент по пътя -> не може да се измери.
  const background = (el) => {
    const layers = [];
    for (let p = el; p; p = p.parentElement) {
      const cs = getComputedStyle(p);
      if (cs.backgroundImage && cs.backgroundImage !== 'none') return null;
      const c = parse(cs.backgroundColor);
      if (c && c.a > 0) { layers.push(c); if (c.a >= 1) break; }
    }
    let base = {r: 255, g: 255, b: 255, a: 1};
    for (let i = layers.length - 1; i >= 0; i--) base = over(layers[i], base);
    return base;
  };
  const hex = (c) => '#' + [c.r, c.g, c.b].map(v => Math.round(v).toString(16).padStart(2, '0')).join('');
  const label = (el) => {
    let s = el.tagName.toLowerCase();
    if (el.id) s += '#' + el.id;
    else if (el.classList.length) s += '.' + el.classList[0];
    const t = (el.innerText || el.value || el.getAttribute('aria-label') || '').trim().replace(/\s+/g, ' ');
    return t ? s + ' "' + t.slice(0, 30) + '"' : s;
  };

  const out = {viewport: [vw, vh]};
  out.overflow_px = Math.max(0, document.documentElement.scrollWidth - vw);

  // Текст
  const sizes = {}, lowContrast = [], smallText = [];
  let unknownContrast = 0, textCount = 0, minContrast = null, minText = null;
  const accent = cfg.accent ? cfg.accent.toLowerCase() : null;
  let accentUses = 0;
  for (const el of document.body.querySelectorAll('*')) {
    if (!visible(el)) continue;
    const cs = getComputedStyle(el);
    if (accent) {
      const cols = [cs.color, cs.backgroundColor, cs.borderTopColor];
      const hasText = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
      const used = cols.some((c, i) => {
        const p = parse(c);
        if (!p || p.a === 0 || hex(p) !== accent) return false;
        if (i === 0) return hasText;                              // цвят на текста: само ако има текст
        if (i === 2) return parseFloat(cs.borderTopWidth) > 0;   // рамка: само ако се вижда
        return true;
      });
      if (used) accentUses++;
    }
    const own = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    if (!own) continue;
    textCount++;
    const px = parseFloat(cs.fontSize);
    const key = String(Math.round(px * 10) / 10);
    sizes[key] = (sizes[key] || 0) + 1;
    if (minText === null || px < minText) minText = px;
    if (px < cfg.min_text_px) smallText.push(label(el) + ' ' + key + 'px');
    const fg0 = parse(cs.color), bg = background(el);
    if (!fg0 || !bg) { unknownContrast++; continue; }
    const fg = over(fg0, bg);
    const l1 = lum(fg), l2 = lum(bg);
    const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
    const bold = Number(cs.fontWeight) >= 700;
    const large = px >= 24 || (bold && px >= 18.66);
    const need = large ? Math.min(cfg.min_contrast, 3.0) : cfg.min_contrast;
    if (minContrast === null || ratio < minContrast) minContrast = ratio;
    if (ratio < need) lowContrast.push(label(el) + ' ' + ratio.toFixed(2) + ':1 (иска ' + need + ')');
  }
  out.text_elements = textCount;
  out.font_sizes = Object.keys(sizes).map(Number).sort((a, b) => a - b);
  out.min_text_px = minText;
  out.small_text = smallText;
  out.min_contrast = minContrast === null ? null : Math.round(minContrast * 100) / 100;
  out.low_contrast = lowContrast;
  out.unknown_contrast = unknownContrast;
  out.accent_uses = accent ? accentUses : null;

  // Действия
  const small = [];
  let first = 0, total = 0;
  for (const el of document.querySelectorAll(cfg.actions)) {
    if (!visible(el)) continue;
    total++;
    const r = el.getBoundingClientRect();
    if (inFirst(r)) first++;
    const inline = getComputedStyle(el).display === 'inline' && el.closest('p,li,dd,td,blockquote');
    if (!inline && (r.width < cfg.min_target_px - 0.01 || r.height < cfg.min_target_px - 0.01))
      small.push(label(el) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
  }
  out.actions_total = total;
  out.actions_first_screen = first;
  out.small_targets = small;

  // Водещата задача
  out.primary = null;
  if (cfg.primary) {
    const els = [...document.querySelectorAll(cfg.primary)].filter(visible);
    out.primary = {matches: els.length, in_first_screen: false, share: 0};
    if (els.length) {
      const r = els[0].getBoundingClientRect();
      const w = Math.max(0, Math.min(r.right, vw) - Math.max(r.left, 0));
      const h = Math.max(0, Math.min(r.bottom, vh) - Math.max(r.top, 0));
      out.primary.in_first_screen = w > 0 && h > 0;
      out.primary.share = Math.round(1e4 * w * h / (vw * vh)) / 1e4;
    }
  }
  return out;
}
"""

MOTION_JS = "() => document.getAnimations().filter(a => a.playState === 'running').length"


def load_spec(path):
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    errors = []
    if not isinstance(spec, dict):
        return None, ["spec: нужен е JSON object"]
    has_page, has_url = isinstance(spec.get("page"), str), isinstance(spec.get("url"), str)
    if has_page == has_url:
        errors.append("spec: задай точно едно от page или url")
    if has_url and not spec["url"].startswith(("http://localhost", "http://127.0.0.1", "https://")):
        errors.append("spec.url: само https:// или локален http")
    vps = spec.get("viewports")
    ok_vp = isinstance(vps, list) and vps and all(
        isinstance(v, list) and len(v) == 2 and all(isinstance(n, int) and not isinstance(n, bool) and 200 <= n <= 8000 for n in v)
        for v in vps)
    if not ok_vp:
        errors.append("spec.viewports: списък от [ширина, височина] в px, цели числа от 200 до 8000")
    limits = spec.get("limits", {})
    if not isinstance(limits, dict):
        errors.append("spec.limits: нужен е object")
        limits = {}
    for k, v in limits.items():
        if k not in KNOWN_LIMITS:
            errors.append("spec.limits.%s: непозната граница" % k)
        elif isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v < 0 or v == float("inf"):
            errors.append("spec.limits.%s: нужно е неотрицателно число" % k)
    for k in ("primary", "actions", "accent"):
        if k in spec and (not isinstance(spec[k], str) or not spec[k].strip()):
            errors.append("spec.%s: нужен е непразен текст" % k)
    acc = spec.get("accent")
    if isinstance(acc, str) and not (len(acc) == 7 and acc[0] == "#" and all(c in "0123456789abcdefABCDEF" for c in acc[1:])):
        errors.append("spec.accent: във вид #rrggbb")
    if "max_accent_uses" in limits and not acc:
        errors.append("spec.limits.max_accent_uses иска spec.accent")
    if "min_primary_share" in limits and "primary" not in spec:
        errors.append("spec.limits.min_primary_share иска spec.primary")
    return spec, errors


def launch(p):
    """Първо вграденият Chromium, после системен Chrome. Връща (browser, грешка)."""
    tried = []
    custom = os.environ.get("FORM_SKILLS_CHROME")
    options = ([{"executable_path": custom, "args": ["--no-sandbox"]}] if custom else []) + [{}]
    for exe in ("/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"):
        if Path(exe).exists():
            options.append({"executable_path": exe, "args": ["--no-sandbox"]})
    for opt in options:
        try:
            return p.chromium.launch(**opt), None
        except Exception as exc:  # noqa: BLE001 - всяка причина значи „няма браузър“
            tried.append(str(exc).splitlines()[0][:120])
    return None, "; ".join(tried)


def judge(m, limits, spec):
    """Връща (нарушения, неизмерими) за един изглед."""
    bad, unknown = [], []
    if m["overflow_px"] > 0:
        bad.append("хоризонтално преливане с %d px" % m["overflow_px"])
    if m["small_targets"]:
        bad.append("%d действия под %g px: %s" % (len(m["small_targets"]), limits["min_target_px"], "; ".join(m["small_targets"][:5])))
    if m["small_text"]:
        bad.append("%d текста под %g px: %s" % (len(m["small_text"]), limits["min_text_px"], "; ".join(m["small_text"][:5])))
    if m["low_contrast"]:
        bad.append("%d текста с нисък контраст: %s" % (len(m["low_contrast"]), "; ".join(m["low_contrast"][:5])))
    if m["unknown_contrast"]:
        unknown.append("%d текста върху изображение или градиент: контрастът не е измерен" % m["unknown_contrast"])
    if "max_font_sizes" in limits and len(m["font_sizes"]) > limits["max_font_sizes"]:
        bad.append("%d различни размера на шрифта при граница %g: %s" % (len(m["font_sizes"]), limits["max_font_sizes"], m["font_sizes"]))
    if "max_accent_uses" in limits and m["accent_uses"] > limits["max_accent_uses"]:
        bad.append("акцентът е ползван %d пъти при граница %g" % (m["accent_uses"], limits["max_accent_uses"]))
    if "max_first_screen_actions" in limits and m["actions_first_screen"] > limits["max_first_screen_actions"]:
        bad.append("%d действия на първия екран при граница %g" % (m["actions_first_screen"], limits["max_first_screen_actions"]))
    pr = m["primary"]
    if pr is None:
        unknown.append("не е зададена водеща задача (primary); йерархията не е проверена")
    elif pr["matches"] == 0:
        bad.append("водещата задача %r не се намира на страницата" % spec["primary"])
    else:
        if pr["matches"] > 1:
            bad.append("водещата задача съвпада с %d елемента; трябва да е една" % pr["matches"])
        if not pr["in_first_screen"]:
            bad.append("водещата задача не е на първия екран")
        elif "min_primary_share" in limits and pr["share"] < limits["min_primary_share"]:
            bad.append("водещата задача заема %.2f%% от първия екран при граница %.2f%%" % (100 * pr["share"], 100 * limits["min_primary_share"]))
    if m.get("running_animations_reduced_motion", 0) > 0:
        bad.append("%d анимации вървят при prefers-reduced-motion: reduce" % m["running_animations_reduced_motion"])
    return bad, unknown


def main(argv):
    if len(argv) not in (2, 3):
        print("Употреба: python3 screen_check.py spec.json [out.json]")
        return 2
    spec_path = Path(argv[1])
    try:
        spec, errors = load_spec(spec_path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        print("CHECK_NOT_RUN\n  - spec-ът не се чете като JSON: %s" % exc)
        return 2
    if errors:
        print("CHECK_NOT_RUN (невалиден вход)")
        for e in errors:
            print("  - " + e)
        return 2
    if "page" in spec:
        page_path = (spec_path.resolve().parent / spec["page"]).resolve()
        if not page_path.is_file():
            print("CHECK_NOT_RUN\n  - страницата %r не съществува" % spec["page"])
            return 2
        target = page_path.as_uri()
    else:
        target = spec["url"]
    limits = dict(DEFAULT_LIMITS)
    limits.update(spec.get("limits", {}))
    cfg = {"actions": spec.get("actions", DEFAULT_ACTIONS), "primary": spec.get("primary"),
           "accent": spec.get("accent"), "min_target_px": limits["min_target_px"],
           "min_text_px": limits["min_text_px"], "min_contrast": limits["min_contrast"]}
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("CHECK_NOT_RUN\n  - липсва Playwright (pip install playwright). Проверката не е изпълнена; това не е отхвърляне на екрана.")
        return 2

    results = []
    with sync_playwright() as p:
        browser, err = launch(p)
        if browser is None:
            print("CHECK_NOT_RUN\n  - няма браузър: %s" % err)
            return 2
        try:
            for w, h in spec["viewports"]:
                ctx = browser.new_context(viewport={"width": w, "height": h}, reduced_motion="reduce")
                page = ctx.new_page()
                try:
                    page.goto(target, wait_until="load", timeout=20000)
                    page.wait_for_timeout(400)
                    m = page.evaluate(MEASURE_JS, cfg)
                    m["running_animations_reduced_motion"] = page.evaluate(MOTION_JS)
                except Exception as exc:  # noqa: BLE001
                    print("CHECK_NOT_RUN\n  - страницата не се зареди или измерването се счупи при %dx%d: %s" % (w, h, str(exc).splitlines()[0][:160]))
                    return 2
                finally:
                    ctx.close()
                results.append(m)
        finally:
            browser.close()

    print("FORM SKILLS v3.7 · screen_check · %s" % spec.get("page", spec.get("url")))
    print("  граници: " + ", ".join("%s=%g" % (k, v) for k, v in sorted(limits.items())))
    any_bad = any_unknown = False
    for m in results:
        bad, unknown = judge(m, limits, spec)
        m["violations"], m["unmeasured"] = bad, unknown
        any_bad |= bool(bad)
        any_unknown |= bool(unknown)
        pr = m["primary"]
        print("  %dx%d: текстове %d, размери на шрифта %s, най-малък %s px, най-нисък контраст %s, действия на първи екран %d от %d%s%s" % (
            m["viewport"][0], m["viewport"][1], m["text_elements"], m["font_sizes"], m["min_text_px"],
            m["min_contrast"], m["actions_first_screen"], m["actions_total"],
            "" if m["accent_uses"] is None else ", акцент %d пъти" % m["accent_uses"],
            "" if pr is None else ", водеща задача %.2f%% от екрана" % (100 * pr["share"])))
        for line in bad:
            print("    ОТХВ " + line)
        for line in unknown:
            print("    липс " + line)
    status, code = ("SCREEN_REJECTED", 2) if any_bad else ("SCREEN_INCOMPLETE", 1) if any_unknown else ("CHECKS_PASS", 0)
    if len(argv) == 3:
        Path(argv[2]).write_text(json.dumps({"status": status, "limits": limits, "views": results}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(status + (" (измереното е в зададените граници; това не е оценка на екрана)" if code == 0 else ""))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
