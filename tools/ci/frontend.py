"""Frontend asset checks for the application shells.

Stage 1 runs `ruff`, `mypy` and `pip-audit` over Python. None of them reads `web/static/web/`. This
module is the project's equivalent for the hand-authored presentation layer: it is hermetic (no
network, no `node_modules`) and it checks the properties a stylesheet or a module can silently lose.

The checks are deliberately structural rather than aesthetic, because a formatter that only compared
whitespace would pass a file whose class names no longer match a template:

    * every required asset exists and every ``{% static %}`` reference in a template resolves to a file;
    * every ``zc-`` class a template applies has a selector in ``app.css``, so a renamed class fails
      here rather than shipping as an unstyled element;
    * the stylesheet keeps the two accessibility baselines this project agreed to - a visible
      ``:focus-visible`` ring and a ``prefers-reduced-motion`` block - and the base template keeps its
      viewport meta tag;
    * the module contains no ``eval``-family call, no ``innerHTML``, no client storage and no
      ``document.cookie`` access, and neither asset hard-codes the product name, which is configuration
      (``ARC-009``, ``PRODUCT NAMING RULE``);
    * every TypeScript source under ``frontend/src`` has a compiled module and every compiled module
      carries the generated banner, so a hand edit to build output or a stale build fails here; and
    * the service worker precaches every compiled module, so the split sources stay available offline.

JavaScript syntax is checked by ``node`` in ``tools/ci/run.sh``, not from Python: a ``subprocess`` call
would need a bandit suppression, and ``CFG-002`` fails on any suppression that is not already recorded
in ``tools/ci/toolchain.py``. Keeping the syntax call in the shell keeps this file free of one.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB = REPO_ROOT / "web"
TEMPLATES = WEB / "templates"
STATIC = WEB / "static"
BASE_TEMPLATE = TEMPLATES / "web" / "base.html"
SERVICE_WORKER = TEMPLATES / "web" / "service-worker.js"
CSS = STATIC / "web" / "css" / "app.css"
JS = STATIC / "web" / "js" / "main.js"
JS_DIR = STATIC / "web" / "js"
FRONTEND = REPO_ROOT / "frontend"
TS_DIR = FRONTEND / "src"

CLASS_ATTRIBUTE = re.compile(r"""class\s*=\s*(?:"([^"]*)"|'([^']*)')""")
CLASS_TOKEN = re.compile(r"\bzc-[A-Za-z0-9]+(?:__[A-Za-z0-9-]+)?(?:--[A-Za-z0-9-]+)?\b")
CSS_SELECTOR = re.compile(r"\.(zc-[A-Za-z0-9]+(?:__[A-Za-z0-9-]+)?(?:--[A-Za-z0-9-]+)?)")
STATIC_TAG = re.compile(r"\{%\s*static\s+'([^']+)'\s*%\}")
SERVICE_WORKER_PRECACHE = re.compile(r'STATIC_PREFIX\s*\+\s*"([^"]+)"')

REQUIRED_CSS_MARKERS = (
    ":focus-visible",
    "prefers-reduced-motion",
    "@media",
)

# Mobile-first upgrades the layout is stated against. Removing one would silently drop the two-column
# shell or the desktop padding. A fixed px width wider than the smallest supported viewport (360px) is
# the other way a shell overflows horizontally, so it is refused too; `max-width` and `min-width` are
# exempt because they shrink rather than force a width.
REQUIRED_BREAKPOINTS = ("min-width: 640px", "min-width: 768px", "min-width: 1024px")
SMALLEST_VIEWPORT_PX = 360
FIXED_WIDTH = re.compile(r"(?<!max-)(?<!min-)\bwidth\s*:\s*(\d+)px\b")

FORBIDDEN_JS = (
    (re.compile(r"\beval\s*\("), "eval() executes a string as code"),
    (re.compile(r"\bnew\s+Function\s*\("), "new Function() is eval by another name"),
    (re.compile(r"document\.write\s*\("), "document.write() can rewrite the document"),
    (re.compile(r"\.innerHTML\b"), "innerHTML turns a server value into executable markup"),
    (
        re.compile(r"\blocalStorage\b"),
        "a credential or token must not be persisted in localStorage",
    ),
    (
        re.compile(r"\bsessionStorage\b"),
        "a credential or token must not be persisted in sessionStorage",
    ),
    (re.compile(r"document\.cookie"), "a script must not read or write the session cookie"),
)

BRAND_LITERAL = "ZayClass"

# The compiled modules carry this banner so a hand edit to build output is detectable: the
# TypeScript sources under ``frontend/src`` are authoritative and ``npm run build`` is the only writer.
GENERATED_MARKER = "@generated. Edit frontend/src/*.ts"


def _javascript_files() -> list[Path]:
    return sorted(JS_DIR.glob("*.js"))


def _typescript_files() -> list[Path]:
    return sorted(TS_DIR.glob("*.ts"))


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _strip_js_comments(source: str) -> str:
    """Blank out ``//`` and ``/* */`` comments while preserving line numbers.

    The forbidden patterns are API usage, and a comment that names an API is not a use of it. Strings
    and template literals are copied through untouched so a URL is not mistaken for a comment.
    """
    output: list[str] = []
    index = 0
    length = len(source)
    in_block = False
    in_line = False
    quote = ""
    while index < length:
        character = source[index]
        following = source[index + 1] if index + 1 < length else ""
        if in_block:
            if character == "*" and following == "/":
                in_block = False
                output.append("  ")
                index += 2
                continue
            output.append("\n" if character == "\n" else " ")
            index += 1
            continue
        if in_line:
            output.append("\n" if character == "\n" else " ")
            in_line = character != "\n"
            index += 1
            continue
        if quote:
            output.append(character)
            if character == "\\" and following:
                output.append(following)
                index += 2
                continue
            if character == quote:
                quote = ""
            index += 1
            continue
        if character == "/" and following == "*":
            in_block = True
            output.append("  ")
            index += 2
            continue
        if character == "/" and following == "/":
            in_line = True
            output.append("  ")
            index += 2
            continue
        if character in ("'", '"', "`"):
            quote = character
        output.append(character)
        index += 1
    return "".join(output)


def _template_classes() -> set[str]:
    found: set[str] = set()
    for path in sorted(TEMPLATES.rglob("*.html")):
        text = _read(path)
        for match in CLASS_ATTRIBUTE.finditer(text):
            attributes = match.group(1) or match.group(2) or ""
            found.update(CLASS_TOKEN.findall(attributes))
    return found


def _stylesheet_selectors() -> set[str]:
    return set(CSS_SELECTOR.findall(_read(CSS)))


def _template_static_references() -> set[str]:
    references: set[str] = set()
    for path in sorted(TEMPLATES.rglob("*.html")):
        references.update(STATIC_TAG.findall(_read(path)))
    return references


def _service_worker_precache() -> set[str]:
    return set(SERVICE_WORKER_PRECACHE.findall(_read(SERVICE_WORKER)))


def _forbidden_uses(source: str) -> list[tuple[int, str]]:
    uses: list[tuple[int, str]] = []
    for number, line in enumerate(_strip_js_comments(source).splitlines(), start=1):
        for pattern, reason in FORBIDDEN_JS:
            if pattern.search(line):
                uses.append((number, reason))
    return uses


def collect_findings() -> list[str]:
    findings: list[str] = []

    for asset in (CSS, JS):
        if not asset.exists():
            findings.append(f"required asset is missing: {asset.relative_to(REPO_ROOT)}")
        elif asset.stat().st_size == 0:
            findings.append(f"required asset is empty: {asset.relative_to(REPO_ROOT)}")
    if findings:
        return findings

    for source in _typescript_files():
        compiled = JS_DIR / f"{source.stem}.js"
        if not compiled.exists():
            findings.append(
                f"TypeScript source {source.name} has no compiled module {compiled.name}; run npm run build"
            )

    for compiled in _javascript_files():
        if GENERATED_MARKER not in _read(compiled):
            findings.append(
                f"{compiled.relative_to(REPO_ROOT)} is missing the generated banner; the compiled "
                "output must be produced from frontend/src by npm run build"
            )

    for reference in sorted(_template_static_references()):
        if not (STATIC / reference).exists():
            findings.append(f"a template references a static file that does not exist: {reference}")

    precached = set(_service_worker_precache())
    for reference in sorted(precached):
        if not (STATIC / reference).exists():
            findings.append(
                f"the service worker precaches a static file that does not exist: {reference}"
            )
    for compiled in _javascript_files():
        if compiled.relative_to(STATIC).as_posix() not in precached:
            findings.append(
                f"the service worker does not precache {compiled.relative_to(REPO_ROOT)}"
            )

    missing_selectors = sorted(_template_classes() - _stylesheet_selectors())
    for class_name in missing_selectors:
        findings.append(f"a template applies .{class_name}, which app.css does not style")

    css = _read(CSS)
    for marker in REQUIRED_CSS_MARKERS:
        if marker not in css:
            findings.append(f"app.css no longer contains the accessibility marker {marker!r}")

    for breakpoint in REQUIRED_BREAKPOINTS:
        if breakpoint not in css:
            findings.append(f"app.css no longer defines the responsive breakpoint {breakpoint!r}")

    for number, line in enumerate(css.splitlines(), start=1):
        for match in FIXED_WIDTH.finditer(line):
            if int(match.group(1)) > SMALLEST_VIEWPORT_PX:
                findings.append(
                    f"app.css:{number}: a fixed width wider than {SMALLEST_VIEWPORT_PX}px can "
                    "overflow the smallest viewport"
                )

    if '<meta name="viewport"' not in _read(BASE_TEMPLATE):
        findings.append("base.html no longer declares a viewport meta tag")

    css_without_comments = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    sources = _javascript_files() + _typescript_files()
    brand_targets = [(CSS.relative_to(REPO_ROOT), css_without_comments)]
    for path in sources:
        brand_targets.append((path.relative_to(REPO_ROOT), _strip_js_comments(_read(path))))
    for relative, text in brand_targets:
        if BRAND_LITERAL in text:
            findings.append(
                f"{relative} hard-codes the product name {BRAND_LITERAL!r}; the brand is configuration"
            )

    for path in sources:
        for number, reason in _forbidden_uses(_read(path)):
            findings.append(f"{path.relative_to(REPO_ROOT)}:{number}: {reason}")

    return findings


def main() -> int:
    findings = collect_findings()
    if findings:
        for finding in findings:
            print(f"FRONTEND: {finding}", file=sys.stderr)
        print(f"frontend checks failed: {len(findings)} finding(s)", file=sys.stderr)
        return 1
    print(
        "frontend checks passed: assets present, "
        f"{len(_template_classes())} template classes styled, "
        "static and precache references resolve, accessibility baselines intact"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
