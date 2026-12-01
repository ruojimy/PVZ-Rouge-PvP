"""Materialize disjoint legal ranked-seven openings with the released wave08 heads."""
import os
os.environ['OPENBLAS_NUM_THREADS'] = '1'
os.environ['OMP_NUM_THREADS'] = '1'
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import json
import random
import subprocess
import numpy as np
from scipy.special import ndtr
from build_native import ROOT, BUILD, OUT, VERSION, sha, dump

SIDES = ('plant','zombie')
START = {'train': 79410000, 'blind-a': 79550000, 'blind-b': 79580000, 'greedy': 79590000}
SIZES = {'train':48, 'blind-a':12, 'blind-b':12, 'greedy':1}
read = lambda p: json.loads(p.read_text(encoding='utf8'))
def distribution(heads, side, action, state, offers):
    model, keys, ids, owners = heads
    h=model[side]
    flags=[float(action['stage']==q) for q in ('opening_ban','opening_pick','second_ban','final_pick')]
    ban=action['kind']=='ban'
    foe=SIDES[side=='plant']
    mine,enemy,bans=state['decks'][side],state['decks'][foe],state['bans']
    flags.extend([not ban,ban,side=='plant',side=='zombie',len(mine)/7,len(enemy)/7,len(bans)/16])
    vec=np.zeros((4,96),dtype=np.float32)
    for group,seq in enumerate((mine,enemy,bans)):
        for k in seq:
            if k in ids:
                i=ids[k];vec[3 if group==2 and owners[i]!=side else group]+=h['cards'][i]
    ix=sorted(ids[k] for k in offers if k in ids)
    ordered=sorted(ix,key=lambda i:-h['prior'][i])[:24]
    ordered.extend(i for i in ix if h['coverage'][i] and i not in ordered)
    if None in offers: ordered.append(len(keys))
    x=np.concatenate([vec.ravel(),np.array(flags,dtype=np.float32)])
    def dense(x,layer):return x@layer[0].T+layer[1]
    def gelu(x):return x*ndtr(x)
    ctx=gelu(dense(x,h['context']))
    both=np.column_stack([np.broadcast_to(ctx,(len(ordered),96)),h['cards'][ordered]])
    values=dense(gelu(dense(both,h['score'])),h['output']).ravel()
    return [keys[ordered[i]] if ordered[i]<len(keys) else None for i in np.argsort(-values,kind='stable')]

def load_heads(p):
    b=read(p); assert b['build']==VERSION
    heads={}
    for side in SIDES:
        h=b[side]
        heads[side]={k:np.array(h[k],dtype=np.float32) for k in ('cards','prior','coverage')}
        heads[side]['prior']=h['prior']
        for k in ('context','score','output'):heads[side][k]=[np.array(h[k][name],dtype=np.float32) for name in ('weights','bias')]
    return heads,b['keys'],{k:i for i,k in enumerate(b['keys'])},b['sides']

def draft(seed, root, heads, greedy=False, probabilities=(.6,.23,.12,.05), anchor_native=False):
    env={**os.environ,'PVZ_RANKED_FAST_HEADS':str(root/'extract/data/pvp/ai/ranked-fast-heads.json')}
    with subprocess.Popen([BUILD/'Release/ranked_draft_room.exe'],cwd=root,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=0x08000000) as room:
        def request(op,**kw):
            room.stdin.write(json.dumps(dict(op=op,**kw),ensure_ascii=False).encode()+b'\n');room.stdin.flush()
            line=room.stdout.readline()
            if not line:raise RuntimeError(room.stderr.read().decode(errors='replace'))
            data=json.loads(line)
            if isinstance(data,dict) and 'error' in data:raise RuntimeError(data['error'])
            return data
        try:
            st=request('start',seed=seed,map='家院',night=False,weather='clear')
            terrain=st['terrain']; rng=random.Random(seed); choices=[]
            while (a:=st['action']) is not None:
                s=a['side'];ban=a['kind']=='ban';target=a.get('target',a['category'])
                keys=[k for k,owner in zip(heads[1],heads[3]) if owner==target and (not ban or ((a['category']=='secret')==k.startswith(('secret:','zsecret:'))))]
                if ban:keys.append(None)
                offers=request('legal',keys=keys,count=len(keys))
                order=distribution(heads,s,a,st,offers)
                native=request('selected')['card']
                estimated=order[0]
                if anchor_native and native!=estimated:
                    assert native in offers,(s,st['step'],native)
                    order=[native]+[card for card in order if card!=native]
                assert native==order[0],(s,st['step'],native,order[:3])
                top=order[:len(probabilities)]; choice=0 if greedy else rng.choices(range(len(top)),weights=probabilities[:len(top)])[0]
                k=top[choice];choices.append({'step':st['step'],'side':s,'rank':choice+1,'card':k,'native_first':native})
                if anchor_native and native!=estimated:choices[-1]['estimated_first']=estimated
                st=request('act',key=k)
            rules=st['rules']; assert rules['build']==VERSION and rules['ranked'] and not rules['extra_slot'] and rules['plant_slots']==rules['zombie_slots']==7
            if st.get('battle_error'):return None
            decks=st['decks']; hist=st['history']
            assert len(hist)==30 and [a['step'] for a in hist]==list(range(1,31))
            assert set(x['stage'] for x in hist)=={'opening_ban','opening_pick','second_ban','final_pick'}
            assert all(len(set(decks[s]))==7 and decks[s]==[x['card'] for x in hist if x['side']==s and x['kind']=='pick'] for s in SIDES)
            assert [x['card'] for x in hist if x['kind']=='ban' and x['card'] is not None]==st['bans']
            return {'seed':seed,'map':'家院','weather':'clear','night':False,'terrain_hash':terrain['terrain_hash'],'rules':rules,'decks':decks,'bans':st['bans'],'draft_history':hist,'sampling':choices}
        finally:room.stdin.close()

def prepare():
    b=read(OUT/'build.json');root=Path(b['data_root']);heads=load_heads(root/'extract/data/pvp/ai/ranked-fast-heads.json')
    raw=subprocess.check_output([BUILD/'Release/ranked_draft_room.exe'],input=b'{"op":"catalog"}\n',cwd=root,timeout=60)
    cards=json.loads(raw.splitlines()[-1])['cards']
    dump(OUT/'native-cards.json',{k:{'behavior':v.get('behavior'),'producer':bool(v.get('producer'))} for k,v in cards.items()})
    plan={'version':VERSION,'release_sha256':b['release'],'draft_sha256':b['draft_bundle'],'sizes':SIZES,'seed_starts':START,'map':'家院','night':False,'weather':'clear','rules':'native ranked, seven slots per seat, complete native picks and bans','draft':'frozen wave08, seeded top-four sampling at 60:23:12:5; native greedy sentinel separately','events':'first eligible resource/cooldown/grave change in each of two windows, at most two per opening per seat on the baseline','event_windows_seconds':[[10,120],[120,300]],'continuations':['r22','immediate','wait until next event (max 6s)','zombie forward grave then spawn; plant immediate defense'], 'plant_options':['r22','economy now','wait for event','defense now'],'regular_seconds':600,'extension_seconds':1200,'split':'train only for fitting; two untouched opening batches, disjoint decks by seat; switch one seat at a time','score':'regular wins first, prolonged unresolved between loss and win; losing never outranks timeout','oracle':'best single fork per opening is hindsight only','evaluation':'single vs repeated interventions; per opponent, outcome transitions, same-opening identical games counted once'}
    if (OUT/'plan.json').exists():assert read(OUT/'plan.json')==plan
    else:dump(OUT/'plan.json',plan)
    pool=OUT/'openings';pool.mkdir(exist_ok=True)
    used={s:set() for s in SIDES}; groups={}
    for part,n in SIZES.items():
        group=[];seed=START[part];attempts=0
        while len(group)<n:
            label=f'{part}-{len(group):03}';folder=pool/label;meta=folder/'opening.json'
            if meta.exists():sc=read(meta);seed=sc['seed']+1
            else:
                sc=draft(seed,root,heads,part=='greedy');seed+=1;attempts+=1
                if sc is None:continue
            sig={s:tuple(sorted(sc['decks'][s])) for s in SIDES}
            if part!='greedy' and any(sig[s] in used[s] for s in SIDES):
                assert not meta.exists();continue
            for s in SIDES:used[s].add(sig[s])
            folder.mkdir(exist_ok=True)
            if not meta.exists():dump(meta,sc)
            group.append(label)
        groups[part]=group;print('drafted',part,len(group),'new attempts',attempts,flush=True)
    dump(OUT/'splits.json',groups)
    jobs=[v for g in groups.values() for v in g]
    atlas=OUT/'atlas.bin'
    if not atlas.exists():
        first=pool/jobs[0]; subprocess.run([BUILD/'Release/native_cold_export.exe',first/'opening.json',first/'cold.json',atlas],cwd=root,capture_output=True,check=True,timeout=150)
    atlas_hash=sha(atlas)
    def export(label):
        folder=pool/label;sc=read(folder/'opening.json')
        if (folder/'index.json').exists():return
        rerun=draft(sc['seed'],root,heads,label.startswith('greedy-'))
        assert rerun==sc,(label,'native re-draft differs')
        cold,draw=folder/'cold.json',folder/'draw.json'
        p=subprocess.run([BUILD/'Release/native_cold_export.exe',folder/'opening.json',cold,'--draw-only',draw],cwd=root,capture_output=True,timeout=180)
        if p.returncode:raise RuntimeError(p.stderr.decode('utf8','replace'))
        received=json.loads(p.stdout.splitlines()[-1])['atlas_sha256'];selected_atlas=atlas
        if received!=atlas_hash:
            selected_atlas=folder/'local-atlas.bin'
            subprocess.run([BUILD/'Release/native_cold_export.exe',folder/'opening.json',cold,selected_atlas],cwd=root,check=True,capture_output=True,timeout=180)
            assert sha(selected_atlas)==received
        info=read(cold);assert info['seed']==sc['seed'] and info['battle']['mode']=='duel' and info['battle']['rules']==sc['rules'] and info['battle']['bans']==sc['bans']
        assert 'map_environment' in info['battle'] and 'ai_zombie_points' in info['battle'] and 'homing_height' in info['constants']
        assert all(info['players'][s]['deck']==sc['decks'][s] for s in SIDES)
        item={**{k:v for k,v in sc.items() if k!='sampling'},'id':'000','cold':cold.name,'draw':draw.name,'cold_sha256':sha(cold),'draw_sha256':sha(draw)}
        dump(folder/'index.json',{'entries':[item],'atlas':Path(os.path.relpath(selected_atlas,folder)).as_posix(),'native_atlas_sha256':received})
    with ThreadPoolExecutor(6) as pool_exec:list(pool_exec.map(export,jobs))
    dump(OUT/'prepared.json',{'version':VERSION,'openings':len(jobs),'atlas_sha256':sha(atlas),'splits_sha256':sha(OUT/'splits.json'),'native_rank_checks':30*len(jobs)})
    print('cold ready',len(jobs),flush=True)

if __name__=='__main__': prepare()

