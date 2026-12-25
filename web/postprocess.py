#!/usr/bin/env python3
"""Compile all figures to SVG, then fix up figure sizes and math fonts in the HTML."""

import re
import subprocess
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from pathlib import Path

BODY_FONT_PT = 10.95


def compile_diagrams(sources: list[Path]) -> None:
    preamble = Path("Napkin.tex").read_text().split(r"\begin{document}")[0]
    pages = "\n".join(
        rf"\begin{{preview}}\input{{{src.as_posix()}}}\end{{preview}}"
        for src in sources
    )
    Path("diagrams-all.tex").write_text(
        preamble
        + "\\usepackage[active,tightpage]{preview}\n\\setlength\\PreviewBorder{60pt}\n"
        + f"\\begin{{document}}\n{pages}\n\\end{{document}}\n"
    )
    latex = subprocess.run(
        [
            "pdflatex",
            "-interaction=nonstopmode",
            "-file-line-error",
            "diagrams-all.tex",
        ],
        check=False,
        capture_output=True,
        text=True,
        errors="replace",
    )
    if latex.returncode != 0:
        sys.exit(
            "\n".join(
                re.findall(r"^\S+:\d+: .*(?:\n.*){3}", latex.stdout, re.MULTILINE)
            )
        )
    # Labels such as \lstick stick out of their TeX box, so crop to the actual ink.
    subprocess.run(
        ["pdfcrop", "--margins", "2", "diagrams-all.pdf", "diagrams-all.pdf"],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    info = subprocess.check_output(["pdfinfo", "diagrams-all.pdf"], text=True)
    count = int(re.search(r"Pages:\s+(\d+)", info)[1])
    if count != len(sources):
        sys.exit(f"{len(sources)} diagrams but {count} pages; see diagrams-all.log")


def to_svg(pdf: Path, svg: Path, page: int = 1) -> None:
    subprocess.run(
        ["pdftocairo", "-svg", "-f", str(page), "-l", str(page), pdf, svg], check=True
    )


def width_pt(svg: Path) -> float:
    return float(re.search(r'<svg[^>]*\bwidth="([\d.]+)', svg.read_text())[1])


MATH_FONTS = {
    "bold": "MATHEMATICAL BOLD",
    "script": "MATHEMATICAL SCRIPT",
    "sans-serif": "MATHEMATICAL SANS-SERIF",
    "monospace": "MATHEMATICAL MONOSPACE",
}
DIGITS = [
    "ZERO",
    "ONE",
    "TWO",
    "THREE",
    "FOUR",
    "FIVE",
    "SIX",
    "SEVEN",
    "EIGHT",
    "NINE",
]


ATTRIBUTE = re.compile(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
TAG = re.compile(
    r"""<([a-zA-Z]\w*)((?:\s+[\w:-]+\s*=\s*(?:"[^"]*"|'[^']*'))*)\s*(/?)>"""
)
UNSUPPORTED = re.compile(
    r"<mstyle mathvariant=|<mfenced|<mo[^>]*fence[^>]*>&#x003[CE];"
)


def styled(char: str, font: str) -> str:
    if not char.isascii() or not char.isalnum():
        return char
    if char.isdigit():
        names = [f"{MATH_FONTS[font]} DIGIT {DIGITS[int(char)]}"]
    else:
        case = "CAPITAL" if char.isupper() else "SMALL"
        names = [
            f"{MATH_FONTS[font]} {case} {char.upper()}",
            f"SCRIPT {case} {char.upper()}",
        ]
    for name in names:
        try:
            return unicodedata.lookup(name)
        except KeyError:
            pass
    return char


def normalize_tag(match: re.Match) -> str:
    """Sort and double-quote attributes, since TeX4ht versions differ on both."""
    name, raw, slash = match.groups()
    attrs = sorted(
        (key, single or double) for key, double, single in ATTRIBUTE.findall(raw)
    )
    text = "".join(
        ' {}="{}"'.format(key, value.replace('"', "&quot;"))
        for key, value in attrs
        if not (name == "math" and key == "xmlns")
    )
    return f"<{name}{text}{' /' if slash else ''}>"


def restyle(match: re.Match) -> str:
    """Browsers ignore mathvariant, so spell the font out in Unicode."""
    font, body = match.groups()
    body = re.sub(r"</mi>\s*<mi>", "", body)
    if font == "normal":
        return re.sub(r"<mi>", '<mi mathvariant="normal">', body)
    return re.sub(
        r"(<m[in]>)([^<]*)",
        lambda m: m[1] + "".join(styled(c, font) for c in m[2]),
        body,
    )


def fix_math(match: re.Match) -> str:
    math = match[0]
    math = re.sub(
        r'<mstyle mathvariant="([\w-]+)">(.*?)</mstyle>',
        restyle,
        math,
        flags=re.DOTALL,
    )
    math = re.sub(r"(<mo\b[^>]*>)\s+", r"\1", math)
    math = re.sub(r'(<mo fence="true"[^>]*>)&#x003C;', r"\1⟨", math)
    math = re.sub(r'(<mo fence="true"[^>]*>)&#x003E;', r"\1⟩", math)
    math = re.sub(r"<mi>\s*([≅∧⊔⟹∪⊕∐∑∏⋃⋂∮])\s*</mi>", r"<mo>\1</mo>", math)
    math = re.sub(
        r'<mfenced close="([^"]*)" open="([^"]*)"[^>]*>(.*?)</mfenced>',
        r"<mrow><mo>\2</mo>\3<mo>\1</mo></mrow>",
        math,
        flags=re.DOTALL,
    )
    math = re.sub(r"<mi[^>]*>𝑚𝑜𝑑</mi>", "<mo>mod</mo>", math)
    math = re.sub(
        r'<div class="multirow">(.*?)</div>', r"<mrow>\1</mrow>", math, flags=re.DOTALL
    )
    return re.sub(
        r'(<math[^>]*>\s*|class="MathClass-(?:open|punct|rel)"[^>]*>[^<]*</mo>\s*)<mo class="MathClass-bin"',
        r'\1<mo class="MathClass-bin" form="prefix"',
        math,
    )


def fix_links(pages: dict[Path, str]) -> dict[Path, str]:
    """TeX4ht sends some links, such as image citations, to the wrong page."""
    ids = {
        page.name: set(re.findall(r' id="([^"]*)"', html))
        for page, html in pages.items()
    }
    homes = {anchor: name for name, anchors in ids.items() for anchor in anchors}

    def fix(match: re.Match) -> str:
        name, anchor = match.groups()
        if anchor in ids.get(name, {anchor}):
            return match[0]
        return (
            f'href="{homes[anchor]}#{anchor}"' if anchor in homes else f'href="{name}"'
        )

    return {
        page: re.sub(r'href="(Napkin\w*\.html)#([^"]*)"', fix, html)
        for page, html in pages.items()
    }


def slugify(html: str) -> str:
    title = re.search(r"<title>(.*?)</title>", html, re.DOTALL)[1]
    number = re.search(r'<span class="titlemark">(?:Part\s+)?(\w+)', unescape(html))
    if number:
        title = title.removeprefix(number[1] + " ")
    title = re.sub(r"\(.*?\)|['’]", "", unescape(title)).lower()
    return re.sub(r"[^a-z0-9]+", "-", title).strip("-")


def semantic_names(pages: dict[Path, str]) -> dict[str, str]:
    names = {"Napkin.html": "index.html"}
    by_number = sorted(pages, key=lambda page: (len(page.name), page.name))
    for page in by_number:
        if page.name in names:
            continue
        slug = slugify(pages[page])
        if page.name.startswith("Napkinpa"):
            slug = f"part-{slug}"
        if f"{slug}.html" in names.values():
            part = re.search(r'href="(Napkinpa\d+\.html)[^"]*">Up<', pages[page])[1]
            slug = f"{slug}-{slugify(pages[Path(part)])}"
        if f"{slug}.html" in names.values():
            sys.exit(f"{page}: duplicate filename {slug}.html")
        names[page.name] = f"{slug}.html"
    return names


def main() -> None:
    sources = sorted(Path("diagrams").glob("*.tex"))
    compile_diagrams(sources)
    figures = [
        *Path("asy").glob("Napkin-*.pdf"),
        *Path("media").glob("*.pdf"),
        *Path("3dfigures/pdf").glob("*.pdf"),
        Path("flowchart-only.pdf"),
    ]
    jobs = [(pdf, pdf.with_suffix(".svg"), 1) for pdf in figures]
    jobs += [
        (Path("diagrams-all.pdf"), src.with_suffix(".svg"), page)
        for page, src in enumerate(sources, start=1)
    ]
    with ThreadPoolExecutor() as pool:
        list(pool.map(lambda job: to_svg(*job), jobs))

    missing = set()

    def add_width(match: re.Match) -> str:
        svg = Path(match[2])
        if not svg.exists():
            missing.add(match[2])
            return match[0]
        return f'{match[1]} style="width:{width_pt(svg) / BODY_FONT_PT:.2f}em"'

    pages = {}
    for page in Path(".").glob("Napkin*.html"):
        html = TAG.sub(normalize_tag, page.read_text())
        html = html.replace("thm-keythms_orig_", "thm-")
        html = re.sub(
            r'(<img alt="diagram" class="diagram" src="([^"]+)")', add_width, html
        )
        html = re.sub(r"<math\b.*?</math>", fix_math, html, flags=re.DOTALL)
        if leftover := UNSUPPORTED.search(html):
            sys.exit(f"{page}: browsers cannot render {leftover[0]}")
        pages[page] = html
    pages = fix_links(pages)
    names = semantic_names(pages)
    for page, html in pages.items():
        html = re.sub(
            r'href="(Napkin\w*\.html)', lambda m: f'href="{names[m[1]]}', html
        )
        Path(names[page.name]).write_text(html)
        page.unlink()
    if missing:
        sys.exit("Missing figures: " + ", ".join(sorted(missing)))


if __name__ == "__main__":
    main()
