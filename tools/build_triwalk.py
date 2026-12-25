"""Compile src/triwalk.cpp standalone (its own main, swap/up-move search).

Same compiler flags as build.py; MV/MT bumped to the library's values so long
annealing runs on large puzzles never hit capacity.

Usage: python tools/build_triwalk.py
"""
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CXX = os.environ.get('CXX', r'E:\vscode\c\bin\g++.exe')
FLAGS = ['-x', 'c++', '-std=c++20', '-O3', '-march=znver4', '-mtune=znver4',
         '-flto', '-funroll-loops', '-fno-rtti',
         '-Wl,--stack,33554432', '-static',
         '-o', str(ROOT / 'build/triwalk.exe'), '-']

if __name__ == '__main__':
    source = (ROOT / 'src/triwalk.cpp').read_text(encoding='utf8')
    source = source.replace('MV = 512', 'MV = 1024').replace('MT = 1 << 14', 'MT = 1 << 15')
    (ROOT / 'build').mkdir(exist_ok=True)
    subprocess.run([CXX] + FLAGS, input=source.encode(), check=True)
