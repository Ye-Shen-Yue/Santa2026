"""Shared ctypes/compiler helpers for the cuda_integration test scripts."""
import ctypes
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / 'build'
SRC = ROOT / 'src'
DATA = ROOT / 'data'
DLL_PATH = BUILD / 'cuda_rebuild.dll'
CPU_REF_EXE = BUILD / 'cuda_integration_cpu_ref.exe'

CL_EXE = Path(r"C:/Program Files (x86)/Microsoft Visual Studio/2022/BuildTools/VC/Tools/MSVC/14.40.33807/bin/Hostx64/x64/cl.exe")

DLL_FLAGS = ['-shared', '-O3', '-std=c++17', '-arch=sm_89']
REF_FLAGS = ['-O3', '-std=c++17', '-arch=sm_89']


def find_nvcc():
    nvcc = shutil.which('nvcc')
    if nvcc:
        return nvcc
    fallback = Path(r"C:/Program Files/NVIDIA GPU Computing Toolkit/CUDA/v12.4/bin/nvcc.exe")
    if fallback.exists():
        return str(fallback)
    raise RuntimeError('nvcc not found')


def run_checked(cmd, what):
    print('RUN:', ' '.join(str(x) for x in cmd))
    p = subprocess.run([str(x) for x in cmd], capture_output=True, text=True,
                       encoding='utf8', errors='replace')
    if p.returncode != 0:
        print(p.stdout)
        print(p.stderr, file=sys.stderr)
        raise RuntimeError(f'{what} failed (rc={p.returncode})')
    return p


def compile_dll(force=False):
    BUILD.mkdir(exist_ok=True)
    src = SRC / 'cuda_rebuild.cu'
    if not force and DLL_PATH.exists() and DLL_PATH.stat().st_mtime >= src.stat().st_mtime:
        return DLL_PATH
    cmd = [find_nvcc(), *DLL_FLAGS, '-ccbin', str(CL_EXE), str(src), '-o', str(DLL_PATH)]
    run_checked(cmd, 'nvcc DLL build')
    if not DLL_PATH.exists():
        raise RuntimeError('DLL not produced')
    return DLL_PATH


def compile_cpu_ref(force=False):
    BUILD.mkdir(exist_ok=True)
    src = SRC / 'cuda_horner.cu'
    if not force and CPU_REF_EXE.exists() and CPU_REF_EXE.stat().st_mtime >= src.stat().st_mtime:
        return CPU_REF_EXE
    cmd = [find_nvcc(), *REF_FLAGS, '-ccbin', str(CL_EXE), str(src), '-o', str(CPU_REF_EXE)]
    run_checked(cmd, 'nvcc CPU ref build')
    if not CPU_REF_EXE.exists():
        raise RuntimeError('CPU ref exe not produced')
    return CPU_REF_EXE


# ---------------------------------------------------------------- ctypes ABI
class GpuContextDesc(ctypes.Structure):
    _fields_ = [
        ('T', ctypes.c_uint64),
        ('L', ctypes.c_uint64),
        ('m', ctypes.c_uint32),
        ('width', ctypes.c_uint32),
        ('vcnt', ctypes.c_uint32),
        ('reserved', ctypes.c_uint32),
        ('leaves', ctypes.POINTER(ctypes.c_uint64)),
        ('vvals', ctypes.POINTER(ctypes.c_uint64)),
    ]


class GpuCand3(ctypes.Structure):
    _fields_ = [
        ('y', ctypes.c_uint64),
        ('z', ctypes.c_uint64),
        ('ctx', ctypes.c_uint32),
        ('a', ctypes.c_uint16),
        ('b', ctypes.c_uint16),
        ('pi', ctypes.c_uint16),
        ('pj', ctypes.c_uint16),
        ('reserved', ctypes.c_uint32),
    ]


class GpuCand4(ctypes.Structure):
    _fields_ = [
        ('y', ctypes.c_uint64),
        ('z', ctypes.c_uint64),
        ('s', ctypes.c_uint64),
        ('ctx', ctypes.c_uint32),
        ('a', ctypes.c_uint16),
        ('b', ctypes.c_uint16),
        ('c', ctypes.c_uint16),
        ('pi', ctypes.c_uint16),
        ('pj', ctypes.c_uint16),
        ('reserved', ctypes.c_uint16),
    ]


class GpuBatchResult(ctypes.Structure):
    _fields_ = [
        ('status', ctypes.c_int32),
        ('ny', ctypes.c_uint32),
        ('n3', ctypes.c_uint32),
        ('n4', ctypes.c_uint32),
        ('ov3', ctypes.c_uint32),
        ('ov4', ctypes.c_uint32),
        ('yov', ctypes.c_uint32),
        ('reserved', ctypes.c_uint32),
        ('h3', ctypes.POINTER(GpuCand3)),
        ('h4', ctypes.POINTER(GpuCand4)),
        ('memset_ms', ctypes.c_float),
        ('h2d_ms', ctypes.c_float),
        ('kernel_ms', ctypes.c_float),
        ('d2h_ms', ctypes.c_float),
        ('total_gpu_ms', ctypes.c_float),
        ('e2e_ms', ctypes.c_float),
    ]


assert ctypes.sizeof(GpuContextDesc) == 48
assert ctypes.sizeof(GpuCand3) == 32
assert ctypes.sizeof(GpuCand4) == 40
assert ctypes.sizeof(GpuBatchResult) == 72


class CudaRebuildDll:
    def __init__(self, path=DLL_PATH):
        self.lib = ctypes.CDLL(str(path))
        self.lib.gpu_init.argtypes = [ctypes.c_int, ctypes.c_int]
        self.lib.gpu_init.restype = ctypes.c_int
        self.lib.gpu_submit_batch.argtypes = [
            ctypes.POINTER(GpuContextDesc), ctypes.c_int, ctypes.POINTER(ctypes.c_uint64)]
        self.lib.gpu_submit_batch.restype = ctypes.c_int
        self.lib.gpu_poll_results.argtypes = [
            ctypes.c_uint64, ctypes.c_int, ctypes.POINTER(GpuBatchResult)]
        self.lib.gpu_poll_results.restype = ctypes.c_int
        self.lib.gpu_release_batch.argtypes = [ctypes.c_uint64]
        self.lib.gpu_release_batch.restype = ctypes.c_int
        self.lib.gpu_shutdown.argtypes = []
        self.lib.gpu_shutdown.restype = ctypes.c_int
        self.lib.gpu_last_error.argtypes = []
        self.lib.gpu_last_error.restype = ctypes.c_char_p
        self.initialized = False

    def last_error(self):
        v = self.lib.gpu_last_error()
        return v.decode('utf8', 'replace') if v else ''

    def init(self, max_batch=32, num_streams=2):
        rc = self.lib.gpu_init(int(max_batch), int(num_streams))
        if rc != 0:
            raise RuntimeError(f'gpu_init failed rc={rc}: {self.last_error()}')
        self.initialized = True

    def shutdown(self):
        if self.initialized:
            rc = self.lib.gpu_shutdown()
            self.initialized = False
            if rc != 0:
                raise RuntimeError(f'gpu_shutdown failed rc={rc}: {self.last_error()}')

    def submit(self, ctxs):
        n = len(ctxs)
        descs = (GpuContextDesc * n)()
        keepalive = []
        for i, c in enumerate(ctxs):
            leaves = (ctypes.c_uint64 * len(c['leaves']))(*c['leaves'])
            vvals = (ctypes.c_uint64 * len(c['vvals']))(*c['vvals'])
            keepalive.append(leaves)
            keepalive.append(vvals)
            d = descs[i]
            d.T = c['T']
            d.L = c['L']
            d.m = len(c['leaves'])
            d.width = c['width']
            d.vcnt = len(c['vvals'])
            d.reserved = 0
            d.leaves = ctypes.cast(leaves, ctypes.POINTER(ctypes.c_uint64))
            d.vvals = ctypes.cast(vvals, ctypes.POINTER(ctypes.c_uint64))
        bid = ctypes.c_uint64(0)
        rc = self.lib.gpu_submit_batch(descs, n, ctypes.byref(bid))
        if rc != 0:
            raise RuntimeError(f'gpu_submit_batch failed rc={rc}: {self.last_error()}')
        return bid.value

    def poll(self, bid, wait_ms=-1):
        res = GpuBatchResult()
        rc = self.lib.gpu_poll_results(bid, int(wait_ms), ctypes.byref(res))
        if rc < 0:
            raise RuntimeError(f'gpu_poll_results failed rc={rc}: {self.last_error()}')
        if rc == 1:
            return None
        h3 = []
        h4 = []
        if res.n3:
            for i in range(res.n3):
                c = res.h3[i]
                h3.append((int(c.ctx), int(c.y), int(c.z), int(c.a), int(c.b), int(c.pi), int(c.pj)))
        if res.n4:
            for i in range(res.n4):
                c = res.h4[i]
                h4.append((int(c.ctx), int(c.y), int(c.z), int(c.s), int(c.a), int(c.b), int(c.c),
                           int(c.pi), int(c.pj)))
        return {
            'ny': int(res.ny),
            'n3': int(res.n3),
            'n4': int(res.n4),
            'ov3': int(res.ov3),
            'ov4': int(res.ov4),
            'yov': int(res.yov),
            'h3': h3,
            'h4': h4,
            'memset_ms': float(res.memset_ms),
            'h2d_ms': float(res.h2d_ms),
            'kernel_ms': float(res.kernel_ms),
            'd2h_ms': float(res.d2h_ms),
            'total_gpu_ms': float(res.total_gpu_ms),
            'e2e_ms': float(res.e2e_ms),
        }

    def release(self, bid):
        rc = self.lib.gpu_release_batch(bid)
        if rc != 0:
            raise RuntimeError(f'gpu_release_batch failed rc={rc}: {self.last_error()}')

    def run_batch(self, ctxs, wait_ms=-1):
        bid = self.submit(ctxs)
        while True:
            r = self.poll(bid, wait_ms)
            if r is not None:
                self.release(bid)
                return r


# ---------------------------------------------------------------- data helpers
def load_contexts(path):
    toks = Path(path).read_text(encoding='utf8').split()
    ctxs = []
    i = 0
    while i < len(toks):
        if toks[i] != 'C':
            i += 1
            continue
        T = int(toks[i + 1]); L = int(toks[i + 2])
        m = int(toks[i + 3]); width = int(toks[i + 4]); vcnt = int(toks[i + 5])
        i += 6
        leaves = list(map(int, toks[i:i + m])); i += m
        vvals = sorted(map(int, toks[i:i + vcnt])); i += vcnt
        ctxs.append(dict(T=T, L=L, m=m, width=width, leaves=leaves, vvals=vvals, vset=set(vvals)))
    return ctxs


def parse_cpu_ref(path):
    h3, h4 = [], []
    for line in Path(path).read_text(encoding='utf8').splitlines():
        if not line.strip():
            continue
        f = line.split()
        if f[0] == 'H3':
            vals = tuple(map(int, f[1:]))
            # H3 ci y z a b pi pj -> (ctx,y,z,a,b,pi,pj)
            ci, y, z, a, b, pi, pj = vals
            h3.append((ci, y, z, a, b, pi, pj))
        elif f[0] == 'H4':
            ci, y, z, s, a, b, c, pi, pj = map(int, f[1:])
            h4.append((ci, y, z, s, a, b, c, pi, pj))
    return h3, h4


def F(u, v, L):
    out = []
    if u != v:
        out.append(abs(u - v))
    s = u + v
    if s <= L:
        out.append(s)
    if u > 1 and v > 1 and u * v <= L:
        out.append(u * v)
    if u > v and v > 1 and u % v == 0:
        out.append(u // v)
    if v > u and u > 1 and v % u == 0:
        out.append(v // u)
    return out
