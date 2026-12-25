#!/usr/bin/env bash
# Usage: web/build.sh [output directory]
# Run after the PDF build, whose figures and bibliography are reused.
set -euo pipefail

cd "$(dirname "$0")/.."
mkdir -p "${1:-html}"
out=$(realpath "${1:-html}")
build=$(mktemp -d)
echo "Building in $build"

cp -R 3dfigures asy media tex web/. ./*.sty ./*.bib \
  Napkin.tex Napkin.bbl cover-art.jpg flowchart-only.pdf "$build"
cd "$build"
mkdir diagrams

grep -hE '^\\(re)?newcommand.*[_^]' tex/macros.tex tex/preamble.tex |
  grep -v nattfm | sed -E 's/^\\(re)?newcommand/\\renewcommand/' >script-macros.tex
# TeX4ht fails if the Xy-pic DVI drivers are already loaded.
sed -i -E '/^\\xyoption\{(ps|dvips)\}/d' tex/Qcircuit.tex
# TeX4ht loses track of a list whose \item is inside another environment.
sed -i '/{enumerate}/d' tex/backmatter/hintsol.tex
make4ht -c napkin.cfg -f html5-common_domfilters Napkin.tex
cat napkin.css >>Napkin.css
python3 postprocess.py

cp --parents ./*.html Napkin.css cover-art.jpg flowchart-only.svg \
  asy/*.svg diagrams/*.svg media/* 3dfigures/pdf/*.svg "$out"
