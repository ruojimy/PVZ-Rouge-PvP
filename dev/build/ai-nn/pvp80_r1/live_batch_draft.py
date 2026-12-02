"""Score concurrent native rooms using batched OpenCL inference on the same production draft heads."""
from collections import Counter
from concurrent.futures import Future
from queue import Empty, Queue
from threading import Thread
import time
import numpy as np
from batch_features import KERNEL as FEATURE_KERNEL
from gpu_draft import DraftScorer, STAGES
from gpu_refine import Sensor


SCORE_KERNELS = r'''
// The card contribution is fixed across all public states for a frozen head.
__kernel void card_terms(__global const float* cards, __global const float* w, __global float* fixed) {
    int j=get_global_id(0), card=get_global_id(1);
    float v=0.f;
    for (int k=0;k<96;++k) v+=w[j*192+96+k]*cards[card*96+k];
    fixed[card*96+j]=v;
}
__kernel void context_terms(__global const float* ctx, __global const float* w, __global const float* b,
                            __global float* moving) {
    int j=get_global_id(0), s=get_global_id(1);
    float v=b[j];
    for (int k=0;k<96;++k) v+=w[j*192+k]*ctx[s*96+k];
    moving[s*96+j]=v;
}
__kernel void all_scores(__global const float* moving, __global const float* fixed, __global const float* ow,
                         __global const float* ob, int cards, __global float* scores) {
    int s=get_group_id(1), card=get_group_id(0), j=get_local_id(0);
    __local float sum[128];
    if (j<96) {
        float z=moving[s*96+j]+fixed[card*96+j];
        sum[j]=ow[j]*gelu(z);
    } else sum[j]=0.f;
    barrier(CLK_LOCAL_MEM_FENCE);
    for(int offset=64;offset;offset>>=1){
        if(j<offset)sum[j]+=sum[j+offset];
        barrier(CLK_LOCAL_MEM_FENCE);
    }
    if(j==0)scores[s*cards+card]=ob[0]+sum[0];
}
'''


class LiveBatchDraft(DraftScorer):
    def __init__(self, bundle, heads, temperature_limit):
        super().__init__()
        self.bundle, self.heads = bundle, heads
        self.ncards = len(heads[1]) + 1
        self.sensor = Sensor(temperature_limit)
        self.sensor.gate()
        program = self.cl.Program(self.context, FEATURE_KERNEL + SCORE_KERNELS).build()
        self.contexts, self.card_terms, self.context_terms, self.all_scores = [
            self.cl.Kernel(program, k) for k in ('contexts', 'card_terms', 'context_terms', 'all_scores')]
        def buffer(n):
            return self.cl.Buffer(self.context, self.cl.mem_flags.READ_WRITE, n*4)
        self.slots, self.flags = buffer(16*120), buffer(16*11)
        self.ctx, self.moving, self.scores = buffer(16*96), buffer(16*96), buffer(16*self.ncards)
        self.fixed = {}
        for side in ('plant','zombie'):
            m = self._model(bundle,heads,side)
            self.fixed[side] = buffer(self.ncards*96)
            self.card_terms(self.queue,(96,self.ncards),None,m['cards'],m['sw'],self.fixed[side])
        self.queue.finish()
        self.batch_sizes = Counter()
        self.group_sizes = Counter()
        self.requests = Queue()
        self.service = Thread(target=self._serve, name='batched-draft-inference')
        self.service.start()

    def logits(self,bundle,heads,st,a):
        assert bundle==self.bundle and heads is self.heads
        side=a['side']
        enemy='plant' if side=='zombie' else 'zombie'
        slots=np.full((4,30),-1,np.int32)
        lengths=[0]*4
        ids,owners=heads[2:]
        for i,seq in enumerate((st['decks'][side],st['decks'][enemy],st['bans'])):
            for key in seq:
                card=ids[key]
                g=3 if i==2 and owners[card]!=side else i
                slots[g,lengths[g]]=card
                lengths[g]+=1
        ban=a['kind']=='ban'
        flags=np.asarray([s==a['stage'] for s in STAGES]+[not ban,ban,side=='plant',side=='zombie',
            len(st['decks'][side])/7,len(st['decks'][enemy])/7,len(st['bans'])/16],np.float32)
        future=Future()
        self.requests.put((side,slots,flags,future))
        return future.result()

    def _score_group(self,side,rows):
        n=len(rows)
        slots=np.stack([r[1] for r in rows])
        flags=np.stack([r[2] for r in rows])
        out=np.empty((n,self.ncards),np.float32)
        m=self._model(self.bundle,self.heads,side)
        self.cl.enqueue_copy(self.queue,self.slots,slots,is_blocking=False)
        self.cl.enqueue_copy(self.queue,self.flags,flags,is_blocking=False)
        ctx=self.contexts(self.queue,(n*128,),(128,),self.slots,self.flags,m['cards'],m['cw'],m['cb'],self.ctx)
        projected=self.context_terms(self.queue,(96,n),None,self.ctx,m['sw'],m['sb'],self.moving)
        scored=self.all_scores(self.queue,(self.ncards*128,n),(128,1),self.moving,self.fixed[side],m['ow'],m['ob'],np.int32(self.ncards),self.scores)
        self.cl.enqueue_copy(self.queue,out,self.scores,is_blocking=True)
        self.kernel_seconds+=sum(event.profile.end-event.profile.start for event in (ctx,projected,scored))*1e-9
        self.calls+=n
        self.group_sizes[n]+=1
        for row,logits in zip(rows,out):
            row[3].set_result(logits)

    def _serve(self):
        while True:
            first=self.requests.get()
            if first is None:return
            batch=[first]
            deadline=time.monotonic()+.004
            while len(batch)<16:
                try:batch.append(self.requests.get(timeout=max(0.,deadline-time.monotonic())))
                except Empty:break
            try:
                self.sensor.gate()
                self.batch_sizes[len(batch)]+=1
                for side in ('plant','zombie'):
                    rows=[r for r in batch if r[0]==side]
                    if rows:self._score_group(side,rows)
            except Exception as exc:
                for r in batch:
                    if not r[3].done():r[3].set_exception(exc)

    def report(self):
        return dict(super().report(),request_batch_histogram=dict(self.batch_sizes),
            same_head_batch_histogram=dict(self.group_sizes),window_ms=4,temperature_pauses=self.sensor.pauses,
            gpu_temperature_peak=max(s[1] for s in self.sensor.samples),candidate_scores=self.ncards*self.calls)

    def close(self):
        self.requests.put(None)
        self.service.join()
