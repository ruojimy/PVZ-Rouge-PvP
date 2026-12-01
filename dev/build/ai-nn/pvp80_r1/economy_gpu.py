"""OpenCL bootstrap ranker. One workgroup owns a policy; chunks avoid long WDDM kernels."""
from economy_rl import REPLAY
from pathlib import Path
import os
import sys
import time
import numpy as np

MEMBERS=128
ITERATIONS=160
SOURCE=r'''
__kernel void optimize(__global const float *x, __global const float *xt,
                       __global const float *prior, __global const float *target,
                       __global const float *weight, __global float *state,
                       int n,int dims,int steps,float learning_rate,float decay) {
    int lane=get_local_id(0), stride=get_local_size(0), model=get_group_id(0);
    __local float coef[384],residual[512];
    for(int k=lane;k<dims;k+=stride)coef[k]=state[model*dims+k];
    barrier(CLK_LOCAL_MEM_FENCE);
    for(int iter=0;iter<steps;++iter){
        for(int i=lane;i<n;i+=stride){
            float z=prior[i];
            for(int k=0;k<dims;++k)z+=xt[k*n+i]*coef[k];
            residual[i]=(1.f/(1.f+exp(-clamp(z,-24.f,24.f)))-target[i])*weight[model*n+i];
        }
        barrier(CLK_LOCAL_MEM_FENCE);
        for(int k=lane;k<dims;k+=stride){
            float g=decay*coef[k];
            for(int i=0;i<n;++i)g+=x[i*dims+k]*residual[i];
            coef[k]-=learning_rate*g;
        }
        barrier(CLK_LOCAL_MEM_FENCE);
    }
    for(int k=lane;k<dims;k+=stride)state[model*dims+k]=coef[k];
}
'''

class RankTrainer:
    def __init__(self):
        sys.path.insert(0,str(REPLAY/'gpu-deps'))
        os.environ['PYOPENCL_NO_CACHE']='1'
        import pyopencl as cl
        started=time.perf_counter()
        dev,=[d for p in cl.get_platforms() for d in p.get_devices(device_type=cl.device_type.GPU)
              if 'NVIDIA' in d.vendor and '5080' in d.name]
        self.cl=cl;self.dev=dev;self.context=cl.Context([dev])
        self.queue=cl.CommandQueue(self.context,properties=cl.command_queue_properties.PROFILING_ENABLE)
        self.program=cl.Program(self.context,SOURCE).build()
        self.kernel=cl.Kernel(self.program,'optimize')
        self.stats=dict(device=dev.name,driver=dev.driver_version,setup_seconds=time.perf_counter()-started,
                        members_per_family=MEMBERS,steps=ITERATIONS,fits=[])

    def fit(self,x,prior,target,weight,decay,label):
        cl=self.cl;flags=cl.mem_flags
        x,prior,target,weight=[np.ascontiguousarray(a,dtype=np.float32) for a in [x,prior,target,weight]]
        n,d=x.shape
        assert n<=512 and d<=384 and weight.shape==(MEMBERS,n)
        w=np.zeros((MEMBERS,d),np.float32)
        start=time.perf_counter()
        buffers=[cl.Buffer(self.context,flags.READ_ONLY|flags.COPY_HOST_PTR,hostbuf=a)
                 for a in (x,np.ascontiguousarray(x.T),prior,target,weight)]
        state=cl.Buffer(self.context,flags.READ_WRITE|flags.COPY_HOST_PTR,hostbuf=w)
        rate=np.float32(.9);decay=np.float32(decay);events=[]
        for _ in range(ITERATIONS//8):
            event=self.kernel(self.queue,(MEMBERS*128,),(128,),*buffers,state,np.int32(n),np.int32(d),np.int32(8),rate,decay)
            events.append(event)
        cl.enqueue_copy(self.queue,w,state,is_blocking=True)
        wall=time.perf_counter()-start
        # Verify independently on the same actual examples, weights and bootstrap indices.
        # Time one full-size family on a single CPU thread as well. This gives a
        # like-for-like update rate without tying up the rollout workers.
        indices=list(range(MEMBERS)) if label=='context-0.035' else [0,MEMBERS//2,MEMBERS-1]
        cpu_start=time.perf_counter()
        cpu=np.zeros((len(indices),d),np.float32)
        cpu_weights=weight if len(indices)==MEMBERS else weight[indices]
        for _ in range(ITERATIONS):
            z=np.clip(cpu@x.T+prior,-24.,24.)
            resid=(1/(1+np.exp(-z))-target)*cpu_weights
            cpu-=rate*(resid@x+decay*cpu)
        cpu_seconds=time.perf_counter()-cpu_start
        diff=float(np.max(np.abs(cpu-w[indices])))
        np.testing.assert_allclose(cpu,w[indices],rtol=5e-4,atol=2e-5)
        self.stats['fits'].append(dict(family=label,examples=n,parameters=d,wall_seconds=wall,
            kernel_seconds=sum(ev.profile.end-ev.profile.start for ev in events)*1e-9,
            verified_cpu_members=indices,cpu_gpu_max_abs=diff,cpu_seconds=cpu_seconds,
            same_batch_cpu_gpu_ratio=cpu_seconds/wall if len(indices)==MEMBERS else None))
        return w.mean(axis=0)
