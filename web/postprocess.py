#!/usr/bin/env python3
"""Compile all figures to SVG, then fix up figure sizes and math fonts in the HTML."""

import re
import subprocess
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor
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


def restyle(match: re.Match) -> str:
    """Browsers ignore mathvariant, so spell the font out in Unicode."""
    font, body = match.groups()
    body = re.sub(r"</mi>\s*<mi\s*>", "", body)
    if font == "normal":
        return re.sub(r"<mi\s*>", '<mi mathvariant="normal">', body)
    return re.sub(
        r"(<m[in]\s*>)([^<]*)",
        lambda m: m[1] + "".join(styled(c, font) for c in m[2]),
        body,
    )


def fix_math(match: re.Match) -> str:
    math = match[0]
    math = re.sub(
        r'<mstyle\s+mathvariant="([\w-]+)"\s*>(.*?)</mstyle>',
        restyle,
        math,
        flags=re.DOTALL,
    )
    math = re.sub(r"(<mo\b[^>]*>)\s+", r"\1", math)
    math = re.sub(r'(<mo fence="true"[^>]*>)&#x003C;', r"\1⟨", math)
    math = re.sub(r'(<mo fence="true"[^>]*>)&#x003E;', r"\1⟩", math)
    math = re.sub(r"<mi\s*>\s*([≅∧⊔⟹∪⊕∐∑∏⋃⋂∮])\s*</mi>", r"<mo>\1</mo>", math)
    math = re.sub(
        r'<mfenced\b[^>]*open="([^"]*)"\s+close="([^"]*)"[^>]*>(.*?)</mfenced>',
        r"<mrow><mo>\1</mo>\3<mo>\2</mo></mrow>",
        math,
        flags=re.DOTALL,
    )
    math = re.sub(
        r'<div class="multirow">(.*?)</div>', r"<mrow>\1</mrow>", math, flags=re.DOTALL
    )
    return re.sub(
        r'(<math[^>]*>\s*|class="MathClass-(?:open|punct|rel)"[^>]*>[^<]*</mo>\s*)<mo(\s+class="MathClass-bin")',
        r'\1<mo form="prefix"\2',
        math,
    )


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

    for page in Path(".").glob("Napkin*.html"):
        html = page.read_text()
        html = re.sub(r'(<img\s+class="diagram"\s+src="([^"]+)")', add_width, html)
        html = re.sub(r"<math\b.*?</math>", fix_math, html, flags=re.DOTALL)
        page.write_text(html)
    if missing:
        sys.exit("Missing figures: " + ", ".join(sorted(missing)))


if __name__ == "__main__":
    main()
