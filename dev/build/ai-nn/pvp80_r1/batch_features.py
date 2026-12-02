"""Batch forward passes over admitted public draft states for offline reinforcement updates."""
from pathlib import Path
import numpy as np
from scipy.special import ndtr
from gpu_draft import DraftScorer,DEST,STAGES
from experiment import games,read,sha

PROOF=DEST/'gpu-batch-training.json'
KERNEL=r'''
#pragma OPENCL FP_CONTRACT OFF
float gelu(float x){return .5f*x*(1.f+erf(x*.7071067811865475f));}
__kernel void contexts(__global const int *slots,__global const float *flags,__global const float *cards,
                       __global const float *w,__global const float *b,__global float *ctx){
    int s=get_group_id(0),lane=get_local_id(0);__local float x[395];
    for(int k=lane;k<395;k+=128){
        if(k>=384){x[k]=flags[s*11+k-384];continue;}
        float sum=0.f;int base=(s*4+k/96)*30;
        for(int j=0;j<30;++j){int id=slots[base+j];if(id<0)break;sum+=cards[id*96+k%96];}
        x[k]=sum;
    }
    barrier(CLK_LOCAL_MEM_FENCE);
    if(lane<96){
        float z=b[lane];for(int j=0;j<395;++j)z+=w[lane*395+j]*x[j];ctx[s*96+lane]=gelu(z);
    }
}
__kernel void choices(__global const float *ctx,__global const int *ids,int top,
                      __global const float *cards,__global const float *w,__global const float *b,
                      __global const float *ow,__global const float *ob,
                      __global float *zout,__global float *hout,__global float *scores){
    int slot=get_group_id(0),s=slot/top,id=ids[slot],lane=get_local_id(0);
    __local float h[96];
    if(lane<96){
        float z=b[lane];
        for(int j=0;j<96;++j)z+=w[lane*192+j]*ctx[s*96+j];
        for(int j=0;j<96;++j)z+=w[lane*192+96+j]*cards[id*96+j];
        zout[slot*96+lane]=z;h[lane]=gelu(z);hout[slot*96+lane]=h[lane];
    }
    barrier(CLK_LOCAL_MEM_FENCE);
    if(lane==0){float a=ob[0];for(int j=0;j<96;++j)a+=ow[j]*h[j];scores[slot]=a;}
}
'''

def training_decisions(rows,anchors=False):
    decisions=[]
    for r in rows:
        sc=r['openings']['sample'];step=r['step'];keys=[c['chosen'] for c in r['choices']]
        if anchors:
            options=[(i,[a['first'],a['card']]) for i,a in enumerate(sc['sampling'])
                     if a['side']=='zombie' and a['first']!=a['card'] and i!=step]
            if not options:continue
            step,keys=options[r['seed']%len(options)]
        decisions.append((r,step,keys,anchors))
    return decisions

def pack(decisions,heads):
    n=len(decisions);ids=heads[2]
    slots=np.full((n,4,30),-1,np.int32);flags=np.empty((n,11),np.float32);choices=np.empty((n,2),np.int32)
    for row,(record,step,keys,_) in enumerate(decisions):
        history=record['openings']['sample']['draft_history'];action=history[step]
        assert action['side']=='zombie'
        counts=[0,0,0,0]
        for a in history[:step]:
            k=a['card']
            if k is None:continue
            i=ids[k]
            group=(2 if heads[3][i]=='zombie' else 3) if a['kind']=='ban' else (0 if a['side']=='zombie' else 1)
            slots[row,group,counts[group]]=i;counts[group]+=1
        ban=action['kind']=='ban'
        flags[row]=[action['stage']==s for s in STAGES]+[not ban,ban,False,True,counts[0]/7,counts[1]/7,(counts[2]+counts[3])/16]
        choices[row]=[len(ids) if k is None else ids[k] for k in keys]
    return slots,flags,choices

def cpu_forward(inputs,heads):
    slots,flags,choices=inputs;h=heads[0]['zombie']
    pools=np.zeros((len(slots),4,96),np.float32)
    for j in range(int((slots>=0).sum(axis=2).max())):
        row,group=np.nonzero(slots[:,:,j]>=0)
        pools[row,group]+=h['cards'][slots[row,group,j]]
    data=np.column_stack((pools.reshape(len(slots),384),flags))
    z=data@h['context'][0].T+h['context'][1];ctx=z*ndtr(z)
    features=np.concatenate((np.broadcast_to(ctx[:,None,:],(*choices.shape,96)),h['cards'][choices]),axis=2)
    z=(features.reshape(-1,192)@h['score'][0].T+h['score'][1]).reshape(*choices.shape,96)
    hidden=z*ndtr(z)
    scores=(hidden.reshape(-1,96)@h['output'][0][0]+h['output'][1][0]).reshape(choices.shape)
    return ctx,z,hidden,scores

class BatchFeatures:
    def __init__(self):
        self.base=DraftScorer()
        prg=self.base.cl.Program(self.base.context,KERNEL).build()
        self.ctx_kernel=self.base.cl.Kernel(prg,'contexts');self.score_kernel=self.base.cl.Kernel(prg,'choices')
        self.kernel_seconds=0.;self.models={}
    def forward(self,inputs,heads):
        slots,flags,choices=inputs;n,k=choices.shape;cl=self.base.cl;queue=self.base.queue
        key=id(heads[0]['zombie']);self.models[key]=heads
        m=self.base._model(key,heads,'zombie')
        def upload(a):return cl.Buffer(self.base.context,cl.mem_flags.READ_ONLY|cl.mem_flags.COPY_HOST_PTR,hostbuf=a)
        def empty(a):return cl.Buffer(self.base.context,cl.mem_flags.READ_WRITE,a.nbytes)
        arrays=[np.empty(shape,np.float32) for shape in [(n,96),(n,k,96),(n,k,96),(n,k)]]
        ctx,z,h,scores=[empty(a) for a in arrays]
        a,b,ids=map(upload,(slots,flags,choices))
        event1=self.ctx_kernel(queue,(n*128,),(128,),a,b,m['cards'],m['cw'],m['cb'],ctx)
        event2=self.score_kernel(queue,(n*k*128,),(128,),ctx,ids,np.int32(k),m['cards'],m['sw'],m['sb'],m['ow'],m['ob'],z,h,scores)
        for host,dev in zip(arrays,(ctx,z,h,scores)):cl.enqueue_copy(queue,host,dev,is_blocking=False)
        queue.finish()
        self.kernel_seconds+=sum(ev.profile.end-ev.profile.start for ev in (event1,event2))*1e-9
        return arrays
    def examples(self,rows,anchors=False):
        decisions=training_decisions(rows,anchors)
        ctx,z,hidden,_=self.forward(pack(decisions,games.HEADS),games.HEADS)
        return as_examples(decisions,ctx,z,hidden)

def as_examples(decisions,ctx,z,hidden):
    return dict(ctx=ctx,z=z,diff=hidden[:,0]-hidden[:,1],
        y=np.asarray([0 if anchor else r['utility_difference'] for r,_,_,anchor in decisions],dtype=np.float32),
        foe=np.array([r['foe'] for r,_,_,_ in decisions]),source=np.array(['anchor' if anchor else r.get('source','replay') for r,_,_,anchor in decisions]),
        seed=np.array([r['seed'] for r,_,_,_ in decisions]))

_batch=None
def qualified_batch():
    global _batch
    if not PROOF.is_file():return None
    if _batch is None:
        proof=read(PROOF)
        if not proof['enabled']:return None
        assert proof['implementation']==sha(Path(__file__))
        _batch=BatchFeatures()
    return _batch
