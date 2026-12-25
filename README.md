# An Infinitely Large Napkin

![Last commit](https://img.shields.io/github/last-commit/vEnhance/napkin)
![Forks](https://img.shields.io/github/forks/vEnhance/napkin)
![Stars](https://img.shields.io/github/stars/vEnhance/napkin)

_An Infinitely Large Napkin_ is a light
and mostly self-contained introduction to higher math,
roughly ranging from the undergraduate syllabus to first-year graduate topics.
The Napkin provides a general bird's-eye views of main ideas of fields
and what makes them cool or interesting.
It's less detailed than a real textbook
(but more precise than pop-math books) and assumes proof experience.
So for example, definitions and theorem statements
will typically be complete and precise,
but explanations for why a result "should" be true will supersede formal proofs.

## Download links

- [Full PDF textbook (1000 pages)](https://venhance.github.io/napkin/Napkin.pdf)
- [HTML version (experimental)](https://venhance.github.io/napkin/html/)
- [Generated files, including per-part PDF](https://venhance.github.io/napkin/files.html)
- [Listing on evanchen.cc](https://web.evanchen.cc/napkin.html)

## License and contributing

See [LICENSE.md](LICENSE.md).
Issues and pull requests are welcome.

## Build process

The project can be compiled on a system supporting `latexmk` and `asymptote`,
with a sufficiently recent version of TeX Live.
Simply run `latexmk`.
On a system with nix, just run `nix build`.

After building the PDF and running `./export-flowchart.sh`,
the HTML version can be built with `./web/build.sh`,
which needs `make4ht`, `pdfcrop`, and `pdftocairo`.

## Community solutions

There is a community working on both human-readable and Lean4 proofs
of Napkin problems and examples. See:

- Napkin formal proofs written in Lean4: <https://github.com/napkin-community/proofs>
- Napkin human-readable solutions written in Typst: <https://github.com/napkin-community/solutions>
  - Rendered: <https://napkin-community.github.io/solutions/> (written in Typst)

## Coffee

If you like this project and want to support me,
you can consider [buying me a coffee](https://ko-fi.com/evanchen).

## Star History

[![Star History Chart](https://api.star-history.com/svg?repos=vEnhance/napkin&type=Date)](https://star-history.com/#vEnhance/napkin&Date)
