#!/usr/bin/env python3
"""Compile all figures to SVG, then fix up figure sizes and math fonts in the HTML."""

import re
import subprocess
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from itertools import pairwise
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


COMMENT_OR_TOKEN = re.compile(r"<!--.*?-->|&[#\w]+;|\d+|[^\s\u2061]", re.DOTALL)


def wrap_token(match: re.Match) -> str:
    token = match[0]
    if token.startswith("<!--"):
        return token
    char = unescape(token)
    name = "mn" if char.isdigit() else "mi" if char.isalpha() else "mo"
    return f"<{name}>{token}</{name}>"


def unnest_tokens(math: str) -> str:
    """Browsers parse elements inside mi, mn and mo as HTML, so use mrow there."""
    pieces = re.split(r"(</?m\w+[^>]*>)", math)
    stack = []
    parents = {0: None}
    for i in range(1, len(pieces), 2):
        tag = pieces[i]
        if tag.startswith("</"):
            opened = stack.pop()
            if pieces[opened] == "<mrow>":
                pieces[i] = "</mrow>"
            parents[i + 1] = stack[-1] if stack else None
            continue
        if stack and re.match(r"<m[ino]\b", pieces[stack[-1]]):
            pieces[stack[-1]] = "<mrow>"
        if not tag.endswith("/>"):
            stack.append(i)
        parents[i + 1] = stack[-1] if stack else None
    for i in range(2, len(pieces) - 1, 2):
        if parents[i] is not None and pieces[parents[i]] == "<mrow>":
            pieces[i] = COMMENT_OR_TOKEN.sub(wrap_token, pieces[i])
    return "".join(pieces)


def fix_math(match: re.Match) -> str:
    math = unnest_tokens(match[0])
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


def split_cover(pages: dict[Path, str]) -> dict[Path, str]:
    """Move everything between the version line and the contents to its own page."""
    index = pages[Path("Napkin.html")]
    parts = re.fullmatch(
        r'(.*?<body[^>]*>)(.*?)(<p class="noindent"><span class="fbox"><img alt="cover-art".*?)'
        r'(<div class="tableofcontents">.*)',
        index,
        re.DOTALL,
    )
    notice = parts and re.search(r"<span[^>]*>© ?</span>.*?</a>", parts[3], re.DOTALL)
    if not notice:
        sys.exit("Napkin.html: title page has an unexpected structure")
    head, title, cover, toc = parts.groups()
    copyright_line = re.sub(r"<br[^>]*>", " ", notice[0])
    up = '<div class="crosslinks"><a href="Napkin.html">Up</a></div>'
    cover_head = re.sub(r"<title>.*?</title>", "<title>Cover Page</title>", head)
    pages = {
        **pages,
        Path(
            "Napkin.html"
        ): f'{head}{title}<p class="copyright">{copyright_line}.</p>\n{toc}',
        Path(
            "Napkincover.html"
        ): f"{cover_head}\n{up}\n{cover}\n{up}\n</body>\n</html>\n",
    }
    entry = (
        '<div class="tableofcontents">\n  <span class="chapterToc">&#x00A0;'
        '<a href="Napkincover.html">Cover Page</a></span>\n<br />'
    )
    for name in ("Napkin.html", "Napkinli1.html"):
        pages[Path(name)] = pages[Path(name)].replace(
            '<div class="tableofcontents">', entry, 1
        )
    return pages


def page_title(name: str, html: str) -> str:
    title = re.search(r"<title>(.*?)</title>", html, re.DOTALL)[1]
    return f"Part {title}" if name.startswith("Napkinpa") else title


def reading_order(pages: dict[Path, str]) -> list[str]:
    toc = re.findall(
        r'<span class="(?:part|chapter|likechapter|appendix)Toc">'
        r'[^<]*<a href="(Napkin\w+\.html)',
        pages[Path("Napkinli1.html")],
    )
    first_part = toc.index("Napkinpa1.html")
    order = [
        *toc[:first_part],
        "Napkinli1.html",
        *toc[first_part:],
        "Napkinli2.html",
        "Napkinli3.html",
    ]
    if unlisted := {page.name for page in pages} - {*order, "Napkin.html"}:
        sys.exit("Pages missing from contents: " + ", ".join(sorted(unlisted)))
    return order


def add_navigation(pages: dict[Path, str]) -> dict[Path, str]:
    titles = {page.name: page_title(page.name, html) for page, html in pages.items()}
    order = reading_order(pages)
    following = dict(pairwise(order))
    preceding = {after: before for before, after in pairwise(order)}

    def navigation(name: str, html: str) -> list[str]:
        up = re.search(r'href="(Napkin\w*\.html)[^"]*">Up<', html)
        targets = {
            "Next": following.get(name),
            "Previous": preceding.get(name),
            "Up": up and up[1],
        }
        return [
            f'{label}: <a href="{target}">{titles[target]}</a>'
            for label, target in targets.items()
            if target
        ]

    def add(name: str, html: str) -> str:
        if '<div class="crosslinks">' not in html:
            return html
        links = navigation(name, html)
        contents = '<a href="Napkinli1.html">Contents</a>'
        on_contents = name == "Napkinli1.html"
        bar = ", ".join(links) + ("" if on_contents else f" [{contents}]")
        html = re.sub(
            r'<div class="crosslinks">.*?</div>',
            lambda _: f'<div class="crosslinks">{bar}</div>',
            html,
            flags=re.DOTALL,
        )
        entries = links if on_contents else [*links, contents]
        sidebar = "".join(f"<span>{entry}</span>" for entry in entries)
        toc = re.search(
            r'<div class="(?:like)?sectionTOCS">(.*?)</div>', html, re.DOTALL
        )
        if toc and toc[1].strip():
            sidebar += "<hr />" + re.sub(r' id="[^"]*"', "", toc[1])
        return re.sub(
            r"<body[^>]*>",
            lambda body: f'{body[0]}\n<nav class="sidebar">{sidebar}</nav>',
            html,
        )

    return {page: add(page.name, html) for page, html in pages.items()}


def slugify(html: str) -> str:
    title = re.search(r"<title>(.*?)</title>", html, re.DOTALL)[1]
    number = re.search(r'<span class="titlemark">(?:Part\s+)?(\w+)', unescape(html))
    if number:
        title = title.removeprefix(number[1] + " ")
    title = re.sub(r"\(.*?\)|['’]", "", unescape(title)).lower()
    return re.sub(r"[^a-z0-9]+", "-", title).strip("-")


def semantic_names(pages: dict[Path, str]) -> dict[str, str]:
    names = {"Napkin.html": "index.html", "Napkincover.html": "coverpage.html"}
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
    pages = fix_links(split_cover(pages))
    names = semantic_names(pages)
    pages = add_navigation(pages)
    for page, html in pages.items():
        html = re.sub(
            r'href="(Napkin\w*\.html)', lambda m: f'href="{names[m[1]]}', html
        )
        Path(names[page.name]).write_text(html)
        page.unlink(missing_ok=True)
    if missing:
        sys.exit("Missing figures: " + ", ".join(sorted(missing)))


if __name__ == "__main__":
    main()
