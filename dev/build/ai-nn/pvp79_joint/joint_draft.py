from joint_env import *
import random,subprocess,hashlib
from scipy.special import ndtr

def coupled_pick(seed,step,top,scores):
    """Gumbel-max over standardised model scores. The noise depends only on (seed, step, card),
    so two models compared on one seed share every random draw and differ only where their scores do."""
    s=np.asarray(scores,np.float64)
    sd=float(s.std())
    z=(s-s.mean())/sd if sd>1e-9 else np.zeros_like(s)
    def gumbel(card):
        h=hashlib.blake2b(f'{seed}|{step}|{card}'.encode('utf8'),digest_size=8).digest()
        u=(int.from_bytes(h,'little')+.5)/2**64
        return -np.log(-np.log(u))
    best=int(np.argmax(z+np.asarray([gumbel(k) for k in top])))
    return top[best]

def representation(heads,side,action,decks,bans,options,include_inputs=False):
    model,keys,ids,owners=heads;h=model[side];enemy=opposite(side)
    flags=[float(action['stage']==k) for k in ('opening_ban','opening_pick','second_ban','final_pick')]
    ban=action['kind']=='ban'
    flags.extend([not ban,ban,side=='plant',side=='zombie',len(decks[side])/7,len(decks[enemy])/7,len(bans)/16])
    pools=np.zeros((4,96),np.float32)
    for g,seq in enumerate([decks[side],decks[enemy],bans]):
        for key in seq:
            if key in ids:
                i=ids[key];pools[3 if g==2 and owners[i]!=side else g]+=h['cards'][i]
    def layer(x,k):
        w,b=h[k];y=x@w.T+b;return y*ndtr(y)
    ctx=layer(np.concatenate((pools.ravel(),np.asarray(flags,np.float32))),'context')
    card=h['cards'][[ids[k] if k is not None else len(keys) for k in options]]
    pair=np.column_stack((np.broadcast_to(ctx,(len(options),len(ctx))),card))
    if include_inputs:
        w,b=h['score'];z=pair@w.T+b
        return ctx,z,z*ndtr(z)
    return layer(pair,'score')

def draft(seed,bundle,heads,builtin,style,branch=None,fast_room=None,intervention=None,gpu_ranker=None):
    env={**os.environ,'PVZ_RANKED_FAST_HEADS':str(bundle)}
    weights=[.60,.23,.12,.05] if style=='top4' else [.29,.20,.15,.12,.09,.07,.05,.03]
    rng=random.Random(seed)
    with games.native_popen([fast_room or ROOM],cwd=RELEASE,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          creationflags=subprocess.CREATE_NO_WINDOW) as room:
        def ask(op,**args):
            room.stdin.write(json.dumps(dict(op=op,**args),ensure_ascii=False).encode()+b'\n');room.stdin.flush()
            line=room.stdout.readline()
            if not line:raise RuntimeError(room.stderr.read().decode('utf8','replace'))
            ans=json.loads(line)
            if isinstance(ans,dict) and 'error' in ans:raise RuntimeError(ans['error'])
            return ans
        try:
            st=ask('start',seed=seed,map='家院',night=False,weather='clear');terrain=st['terrain']['terrain_hash'];trace=[]
            while (a:=st['action']) is not None:
                side=a['side'];ban=a['kind']=='ban';u=rng.random()
                if side in builtin:
                    info=ask('builtin');first=key=info['card'];rank=1
                else:
                    focal=intervention is not None and intervention.step==len(trace)
                    if fast_room:
                        count=1 if style=='greedy' else len(weights)
                        groups=intervention.groups if focal else []
                        opts=(gpu_ranker.options(ask,bundle,heads,st,a,count,groups) if gpu_ranker is not None
                              else ask('ranked_options',count=count,groups=groups))
                        top=opts['top'];first=top[0]
                    else:first=ask('selected')['card']
                    key=first;rank=1
                    if style=='coupled':
                        assert fast_room and gpu_ranker is not None and branch is None and not focal
                        scores=opts.get('scores') or [-float(r) for r in range(len(top))]
                        key=coupled_pick(seed,len(trace),top,scores);rank=top.index(key)+1
                    elif style!='greedy':
                        if not fast_room:
                            target=a.get('target',a['category'])
                            offers=[k for k,owner in zip(heads[1],heads[3]) if owner==target and (not ban or (a['category']=='secret')==k.startswith(('secret:','zsecret:')))]
                            if ban:offers.append(None)
                            legal=ask('legal',keys=offers,count=len(offers))
                            top=games.prepare.distribution(heads,side,a,st,legal)
                            assert first in legal
                            top=([first]+[v for v in top if v!=first])[:len(weights)]
                        level=np.cumsum(weights[:len(top)]);rank=1+min(len(top)-1,int(np.searchsorted(level,u*level[-1],side='right')))
                        if branch is not None:
                            rank=branch(len(trace),a,st,top,rank)
                            assert 1<=rank<=len(top)
                        key=top[rank-1]
                        if focal:
                            key=intervention.select(a,top,opts['groups'],rank)
                            rank=top.index(key)+1 if key in top else None
                trace.append(dict(side=side,kind=a['kind'],stage=a['stage'],first=first,rank=rank,card=key))
                st=ask('act',key=key)
            rules=st['rules'];hist=st['history']
            assert rules['build']==VERSION and rules['ranked'] and not rules['extra_slot'] and rules['plant_slots']==rules['zombie_slots']==7
            if st.get('battle_error'):return None,st['battle_error']
            assert len(hist)==30 and all(r['step']==i+1 and all(r[k]==trace[i][k] for k in ('side','card','kind','stage')) for i,r in enumerate(hist))
            assert all(len(set(st['decks'][s]))==7 and st['decks'][s]==[r['card'] for r in hist if r['kind']=='pick' and r['side']==s] for s in SIDES)
            assert st['bans']==[r['card'] for r in hist if r['kind']=='ban' and r['card'] is not None]
            return dict(seed=seed,map='家院',weather='clear',night=False,terrain_hash=terrain,rules=rules,decks=st['decks'],bans=st['bans'],draft_history=hist,sampling=trace),None
        finally:room.stdin.close()

