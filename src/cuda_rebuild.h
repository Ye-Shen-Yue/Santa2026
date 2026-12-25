// Public C interface for the Santa2026 CUDA batch Horner DLL.
// Layout is shared with the Python ctypes test scripts (tools/cuda_integration_*).
#ifndef SANTA_CUDA_REBUILD_H
#define SANTA_CUDA_REBUILD_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#if defined(_WIN32) && defined(SANTA_CUDA_REBUILD_BUILD)
#define SANTA_CUDA_API __declspec(dllexport)
#else
#define SANTA_CUDA_API
#endif

#define GPU_REBUILD_MAX_BATCH 32
#define GPU_REBUILD_MAX_LEAVES 288
#define GPU_REBUILD_MAX_V 512

// One context description. leaves/vvals are host pointers, valid only for the
// duration of gpu_submit_batch() (the DLL copies them).
typedef struct GpuContextDesc {
    uint64_t T;
    uint64_t L;
    uint32_t m;
    uint32_t width;
    uint32_t vcnt;
    uint32_t reserved;
    const uint64_t* leaves;
    const uint64_t* vvals;  // sorted ascending (sorted defensively by the DLL)
} GpuContextDesc;

// Horner3 candidate: T = F(F(F(leaves[pi],leaves[pj]), leaves[b]), leaves[a])
typedef struct GpuCand3 {
    uint64_t y;
    uint64_t z;
    uint32_t ctx;
    uint16_t a;
    uint16_t b;
    uint16_t pi;
    uint16_t pj;
    uint32_t reserved;
} GpuCand3;

// Horner4 candidate: T = F(F(F(F(leaves[pi],leaves[pj]), leaves[c]), leaves[b]), leaves[a])
typedef struct GpuCand4 {
    uint64_t y;
    uint64_t z;
    uint64_t s;
    uint32_t ctx;
    uint16_t a;
    uint16_t b;
    uint16_t c;
    uint16_t pi;
    uint16_t pj;
    uint16_t reserved;
} GpuCand4;

typedef struct GpuBatchResult {
    int32_t status;       // 0 = pending/timeout, 1 = ready, <0 = error
    uint32_t ny;
    uint32_t n3;
    uint32_t n4;
    uint32_t ov3;
    uint32_t ov4;
    uint32_t yov;
    uint32_t reserved;
    const GpuCand3* h3;   // DLL-owned pinned buffer, valid until gpu_release_batch
    const GpuCand4* h4;
    float memset_ms;
    float h2d_ms;
    float kernel_ms;
    float d2h_ms;
    float total_gpu_ms;
    float e2e_ms;         // submit -> result ready wall time (includes queueing)
} GpuBatchResult;

// Returns 0 on success, negative on error. num_streams must be 1 or 2.
// max_batch must be 1..GPU_REBUILD_MAX_BATCH. Re-init requires gpu_shutdown().
SANTA_CUDA_API int gpu_init(int max_batch, int num_streams);

// Queue a batch asynchronously. Returns 0 on success; batch id in out_batch_id.
SANTA_CUDA_API int gpu_submit_batch(const GpuContextDesc* descs, int count, uint64_t* out_batch_id);

// wait_ms: 0 = non-blocking, >0 = timeout ms, <0 = wait indefinitely.
// Returns 0 when results are ready (out->status=1), 1 when pending/timeout
// (out->status=0), negative on error.
SANTA_CUDA_API int gpu_poll_results(uint64_t batch_id, int wait_ms, GpuBatchResult* out);

// Release a batch (results pointers become invalid). Returns 0 on success.
SANTA_CUDA_API int gpu_release_batch(uint64_t batch_id);

// Wait for all work, free all CUDA/pinned resources. Returns 0 on success.
SANTA_CUDA_API int gpu_shutdown(void);

// Human-readable message for the most recent error (never NULL).
SANTA_CUDA_API const char* gpu_last_error(void);

#ifdef __cplusplus
}
#endif

#endif  // SANTA_CUDA_REBUILD_H
