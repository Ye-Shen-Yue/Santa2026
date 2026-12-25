import subprocess
from pathlib import Path

import build

# Dual-root joint rebuild, compiled over the same triwalk prefix as build.py.
ROOT = Path(__file__).resolve().parent.parent
CODE = build.source + (ROOT / 'src/dual.cpp').read_text(encoding='utf8')
TARGET = ROOT / 'build/dual.exe'
FLAGS = ['-x', 'c++', '-std=c++20', '-O3', '-march=znver4', '-mtune=znver4',
         '-flto', '-funroll-loops', '-fno-rtti',
         '-Wl,--stack,33554432', '-static', '-o', str(TARGET), '-']

if __name__ == '__main__':
    (ROOT / 'build').mkdir(exist_ok=True)
    subprocess.run([build.CXX] + FLAGS, input=CODE.encode(), check=True)
