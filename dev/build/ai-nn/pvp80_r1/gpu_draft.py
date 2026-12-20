"""Use resident NVIDIA draft weights and the pinned native room's legality queries."""
from pathlib import Path
from threading import Lock
import os
import sys
import numpy as np

from experiment import OUT,sha,read,save,timestamp

DEST=OUT/'reinforce-economy'
QUALIFIED=DEST/'gpu-draft-qualification.json'
STAGES=('opening_ban','opening_pick','second_ban','final_pick')
SOURCE=r'''
#pragma OPENCL FP_CONTRACT OFF
float gelu(float x){return .5f*x*(1.f+erf(x*.7071067811865475f));}
__kernel void context(__global const int *slots,__global const float *flags,
                      __global const float *cards,__global const float *weights,
                      __global const float *bias,__global float *ctx){
    int lane=get_local_id(0);
    __local float input[395];
    for(int i=lane;i<395;i+=128){
        if(i>=384){input[i]=flags[i-384];continue;}
        int group=i/96,k=i%96;float v=0.f;
        for(int j=0;j<30;++j){int id=slots[group*30+j];if(id<0)break;v+=cards[id*96+k];}
        input[i]=v;
    }
    barrier(CLK_LOCAL_MEM_FENCE);
    if(lane<96){
        float v=bias[lane];
        for(int j=0;j<395;++j)v+=weights[lane*395+j]*input[j];
        ctx[lane]=gelu(v);
    }
}
__kernel void card_scores(__global const float *ctx,__global const float *cards,
                          __global const float *sw,__global const float *sb,
                          __global const float *ow,__global const float *ob,__global float *scores){
    int card=get_group_id(0),lane=get_local_id(0);
    __local float h[96];
    if(lane<96){
        float v=sb[lane];
        for(int j=0;j<96;++j)v+=sw[lane*192+j]*ctx[j];
        for(int j=0;j<96;++j)v+=sw[lane*192+96+j]*cards[card*96+j];
        h[lane]=gelu(v);
    }
    barrier(CLK_LOCAL_MEM_FENCE);
    if(lane==0){float v=ob[0];for(int j=0;j<96;++j)v+=ow[j]*h[j];scores[card]=v;}
}
'''

class DraftScorer:
    def __init__(self):
        sys.path.insert(0,str(OUT/'draft-branches/gpu-deps'))
        os.environ['PYOPENCL_NO_CACHE']='1'
        import pyopencl as cl
        dev,=[d for p in cl.get_platforms() for d in p.get_devices(device_type=cl.device_type.GPU)
              if 'NVIDIA' in d.vendor and '5080' in d.name]
        self.cl=cl;self.dev=dev;self.context=cl.Context([dev])
        self.queue=cl.CommandQueue(self.context,properties=cl.command_queue_properties.PROFILING_ENABLE)
        prg=cl.Program(self.context,SOURCE).build()
        self.make_context=cl.Kernel(prg,'context');self.score=cl.Kernel(prg,'card_scores')
        self.params={};self.offers={};self.lock=Lock();self.calls=0;self.fallbacks=0;self.kernel_seconds=0.

    def _model(self,bundle,heads,side):
        key=(str(bundle),side)
        if key not in self.params:
            cl=self.cl;h=heads[0][side]
            def const(a):
                return cl.Buffer(self.context,cl.mem_flags.READ_ONLY|cl.mem_flags.COPY_HOST_PTR,
                                 hostbuf=np.ascontiguousarray(a,dtype=np.float32))
            def buffer(n):return cl.Buffer(self.context,cl.mem_flags.READ_WRITE,n*4)
            self.params[key]=dict(cards=const(h['cards']),cw=const(h['context'][0]),cb=const(h['context'][1]),
                sw=const(h['score'][0]),sb=const(h['score'][1]),ow=const(h['output'][0]),ob=const(h['output'][1]),
                slots=buffer(120),flags=buffer(11),ctx=buffer(96),scores=buffer(len(heads[1])+1))
        return self.params[key]

    def logits(self,bundle,heads,st,a):
        side=a['side'];enemy='plant' if side=='zombie' else 'zombie'
        bykey=heads[2];owners=heads[3];slots=np.full((4,30),-1,np.int32);length=[0]*4
        for g,seq in enumerate((st['decks'][side],st['decks'][enemy],st['bans'])):
            for k in seq:
                if k not in bykey:continue
                i=bykey[k];group=3 if g==2 and owners[i]!=side else g
                slots[group,length[group]]=i;length[group]+=1
        ban=a['kind']=='ban'
        flags=np.asarray([a['stage']==stage for stage in STAGES]+[not ban,ban,side=='plant',side=='zombie',
            len(st['decks'][side])/7,len(st['decks'][enemy])/7,len(st['bans'])/16],dtype=np.float32)
        result=np.empty(len(heads[1])+1,np.float32)
        with self.lock:
            model=self._model(bundle,heads,side)
            self.cl.enqueue_copy(self.queue,model['slots'],slots,is_blocking=False)
            self.cl.enqueue_copy(self.queue,model['flags'],flags,is_blocking=False)
            ctx=self.make_context(self.queue,(128,),(128,),*[model[k] for k in ('slots','flags','cards','cw','cb','ctx')])
            scores=self.score(self.queue,(len(result)*128,),(128,),*[model[k] for k in ('ctx','cards','sw','sb','ow','ob','scores')])
            self.cl.enqueue_copy(self.queue,result,model['scores'],is_blocking=True)
            self.calls+=1
            self.kernel_seconds+=sum(ev.profile.end-ev.profile.start for ev in (ctx,scores))*1e-9
        return result

    def options(self,ask,bundle,heads,st,a,count,groups,allow_native_fallback=True):
        if groups:return ask('ranked_options',count=count,groups=groups)
        side=a['side'];target=a.get('target',a['category']);ban=a['kind']=='ban'
        cache_key=(str(bundle),side,target,a['category'],ban)
        if cache_key not in self.offers:
            keys,ids,owners=heads[1:];h=heads[0][side]
            candidates=[k for k,o in zip(keys,owners) if o==target and (not ban or (a['category']=='secret')==k.startswith(('secret:','zsecret:')))]
            self.offers[cache_key]=(sorted(candidates,key=lambda k:-h['prior'][ids[k]]),
                [k for k in candidates if h['coverage'][ids[k]]])
        priority,coverage=self.offers[cache_key]
        logits=self.logits(bundle,heads,st,a)
        leaders=ask('legal',keys=priority,count=24)
        known=set(leaders);boundary=priority.index(leaders[-1])+1 if len(leaders)==24 else len(priority)
        impossible=set(priority[:boundary])-known
        shortlist=leaders+[k for k in coverage if k not in known and k not in impossible]
        if ban:shortlist.append(None)
        def value(k):return float(logits[len(heads[1]) if k is None else heads[2][k]])
        ranked=sorted(shortlist,key=value,reverse=True)
        # Beyond the (count+1)-th known legal card, no item can affect the answer or its tie margin.
        want=count+1;already=0;unknown=[]
        for k in ranked:
            if k in known:
                already+=1
                if already==want:break
            else:unknown.append(k)
        if unknown:known.update(ask('legal',keys=unknown,count=want))
        top=[k for k in ranked if k in known][:want]
        assert top
        if allow_native_fallback and any(abs(value(k)-value(l)) <= .00015+.00002*max(abs(value(k)),abs(value(l))) for k,l in zip(top,top[1:])):
            with self.lock:self.fallbacks+=1
            native=ask('ranked_options',count=count,groups=[])
            # Scores ride along for coupled sampling; the native order stays authoritative.
            return dict(native,scores=[value(k) for k in native['top']])
        return dict(top=top[:count],groups=[],scores=[value(k) for k in top[:count]])

    def report(self):
        with self.lock:
            return dict(device=self.dev.name,driver=self.dev.driver_version,scored_actions=self.calls,
                        native_tie_fallbacks=self.fallbacks,kernel_seconds=self.kernel_seconds)

_service=None
_service_lock=Lock()
def qualified_scorer():
    global _service
    if not QUALIFIED.exists():return None
    with _service_lock:
        if _service is None:
            report=read(QUALIFIED)
            if not report['enabled']:return None
            assert report['implementation']==sha(Path(__file__))
            _service=DraftScorer()
        return _service

def save_runtime():
    if _service is not None:save(DEST/'gpu-draft-runtime.json',dict(time=timestamp(),**_service.report()))
