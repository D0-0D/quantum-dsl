#!/usr/bin/env bash
# 用 Windows 上的 TeX Live 编译 main.tex, 产物 main.pdf 放在本目录 (不入库)。
# 先拷到 Windows 临时目录再编译: 在 \\wsl.localhost 路径下直接跑 xelatex, PDF 会被写到 C:\Windows。
set -euo pipefail
cd "$(dirname "$0")"
TEXBIN=${TEXBIN:-/mnt/c/texlive/2024/bin/windows}
python3 svg2pdf.py
W=$(wslpath "$(cd /mnt/c && cmd.exe /c 'echo %TEMP%' 2>/dev/null | tr -d '\r')")/qdsl-report
mkdir -p "$W"
cp -r main.tex preamble.tex sections fig "$W/"
cd "$W"
"$TEXBIN/latexmk.exe" -xelatex -interaction=nonstopmode -halt-on-error main.tex > build.out 2>&1 || { grep -a -A6 '^!' main.log | head -40; tail -5 build.out; exit 1; }
cp main.pdf "$OLDPWD/"
echo "→ $OLDPWD/main.pdf"
grep -a 'Missing character\|undefined\|multiply defined\|Overfull .hbox' main.log | sort | uniq -c | sort -rn | head -30 || true
