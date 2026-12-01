"""Fit the zombie scorer's final layer to paired native draft outcomes."""
from branches import DEST
import os
import sys
import time
from pathlib import Path
from statistics import median
import numpy as np
from threadpoolctl import threadpool_limits

MODELS=128
STEPS=160
RATE=1.2
DECAY=.055
KERNEL=r'''
__kernel void fit_pairs(__global const float *features, __global const float *transposed,
                        __global const float *base, __global const float *targets,
                        __global const float *weights, __global float *output,
                        int n, int dims, int steps, float rate, float decay) {
    int id=get_local_id(0), model=get_group_id(0);
    __local float w[128], residual[128];
    w[id]=0.0f;
    barrier(CLK_LOCAL_MEM_FENCE);
    for(int step=0; step<steps; ++step) {
        if(id<n) {
            float z=base[id];
            for(int d=0;d<dims;++d) z+=transposed[d*n+id]*w[d];
            float prob=1.0f/(1.0f+exp(-clamp(z,-24.0f,24.0f)));
            residual[id]=(prob-targets[id])*weights[model*n+id];
        }
        barrier(CLK_LOCAL_MEM_FENCE);
        if(id<dims) {
            float grad=decay*w[id];
            for(int row=0;row<n;++row) grad+=features[row*dims+id]*residual[row];
            w[id]-=rate*grad;
        }
        barrier(CLK_LOCAL_MEM_FENCE);
    }
    if(id<dims) output[model*dims+id]=w[id];
}
'''

def cpu_fit(x,base,target,weights):
    w=np.zeros((len(weights),x.shape[1]),np.float32)
    for _ in range(STEPS):
        z=np.clip(w@x.T+base,-24,24)
        residual=(1/(1+np.exp(-z))-target)*weights
        w-=RATE*(residual@x + DECAY*w)
    return w

def solve(x,base,target,advantage):
    deps=DEST/'gpu-deps'
    sys.path.insert(0,str(deps))
    os.environ['PYOPENCL_NO_CACHE']='1'
    import pyopencl as cl
    rng=np.random.default_rng(803128)
    counts=rng.multinomial(len(x),np.full(len(x),1/len(x)),size=MODELS)
    sample_weight=counts*np.minimum(1,np.abs(advantage)/1.5)
    sample_weight/=np.maximum(1,sample_weight.sum(axis=1))[:,None]
    x,base,target,sample_weight=(np.ascontiguousarray(v,dtype=np.float32) for v in [x,base,target,sample_weight])
    assert x.shape[0]<=128 and x.shape[1]<=128
    clock=time.perf_counter
    start=clock()
    devices=[d for platform in cl.get_platforms() for d in platform.get_devices(device_type=cl.device_type.GPU)
             if 'NVIDIA' in d.vendor and '5080' in d.name]
    if len(devices)!=1:raise RuntimeError(('expected RTX 5080',devices))
    d=devices[0];ctx=cl.Context([d]);queue=cl.CommandQueue(ctx)
    program=cl.Program(ctx,KERNEL).build()
    kernel=cl.Kernel(program,'fit_pairs')
    cold=clock()-start
    def gpu_fit():
        flags=cl.mem_flags
        buf=[cl.Buffer(ctx,flags.READ_ONLY|flags.COPY_HOST_PTR,hostbuf=a)
             for a in [x,np.ascontiguousarray(x.T),base,target,sample_weight]]
        w=np.empty((MODELS,x.shape[1]),np.float32)
        dst=cl.Buffer(ctx,flags.WRITE_ONLY,w.nbytes)
        kernel(queue,(MODELS*128,),(128,),*buf,dst,np.int32(len(x)),np.int32(x.shape[1]),np.int32(STEPS),
               np.float32(RATE),np.float32(DECAY))
        cl.enqueue_copy(queue,w,dst,is_blocking=True)
        return w
    start=clock();reference=gpu_fit();first=clock()-start
    gpu_ms=[];cpu_ms={}
    for n in (1,4):
        with threadpool_limits(limits=n,user_api='blas'):
            cpu=cpu_fit(x,base,target,sample_weight)
            times=[]
            for _ in range(7):
                start=clock();cpu=cpu_fit(x,base,target,sample_weight);times.append((clock()-start)*1000)
            cpu_ms[str(n)]=median(times)
            np.testing.assert_allclose(reference,cpu,rtol=2e-4,atol=2e-5)
    for _ in range(7):
        start=clock();out=gpu_fit();gpu_ms.append((clock()-start)*1000)
        assert np.array_equal(out,reference)
    return reference.mean(axis=0),dict(device=d.name,driver=d.driver_version,backend='OpenCL on NVIDIA GPU',binding=cl.VERSION_TEXT,
        models=MODELS,steps=STEPS,lr=RATE,l2=DECAY,shape=list(x.shape),repetitions=7,gpu_ms=median(gpu_ms),
        gpu_setup_and_compile_ms=cold*1000,gpu_first_fit_ms=first*1000,cpu_ms=cpu_ms,max_abs_cpu_gpu=float(np.max(np.abs(cpu-reference))),
        buffers_bytes=int(2*x.nbytes+base.nbytes+target.nbytes+sample_weight.nbytes+reference.nbytes))
