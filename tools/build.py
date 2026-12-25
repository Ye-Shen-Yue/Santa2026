import os
import subprocess
from pathlib import Path

from replay import ROOT

# Use the public Nov 25 value-set representation and order annealer as a library.
# Dataset: goodpjw2008/santa-2026-dag-lns-programs. Keep its source intact.
source = (ROOT / 'src/triwalk.cpp').read_text(encoding='utf8')
source = source[:source.index('    int mark[MV]')] + '};' + chr(10)
headers = 'algorithm array bit cassert chrono cmath cstdint cstdlib cstring iostream memory queue set stdexcept string vector'
source = source.replace('#include <bits/stdc++.h>', chr(10).join(f'#include <{h}>' for h in headers.split()))
start = source.index('static bool CPU_CLOCK')
stop = source.index('struct Rng')
source = source[:start] + '''static double now() {
    return chrono::duration<double>(chrono::steady_clock::now().time_since_epoch()).count();
}
''' + source[stop:]
source = source.replace('MV = 512', 'MV = 1024').replace('MT = 1 << 14', 'MT = 1 << 15')
source = source.replace('rebuildPairs(); zeroed.clear();', 'zeroed.clear();')
source = source.replace('void delFull(int s) { pairs<false>(val[s]); delLight(s); }', 'void delFull(int s) { delLight(s); }')
source = source.replace('void delFull(int s) { pairs<false>(val[s]); delLight(s); }', 'void delFull(int s) { delLight(s); }')
source = source.replace('pairs<false>(val[s]); delLight(s);', 'delLight(s);')
# Compile the new search loop only. No public swap or single-value search.
code = source + (ROOT / 'src/rebuild.cpp').read_text(encoding='utf8')
CXX = os.environ.get('CXX', r'E:\vscode\c\bin\g++.exe')
flags = ['-x', 'c++', '-std=c++20', '-O3', '-march=znver4', '-mtune=znver4',
         '-flto', '-funroll-loops', '-fno-rtti',
         '-Wl,--stack,33554432', '-static',
         '-o', str(ROOT / 'build/rebuild.exe'), '-']
if __name__ == '__main__':
    (ROOT / 'build').mkdir(exist_ok=True)
    subprocess.run([CXX] + flags, input=code.encode(), check=True)
