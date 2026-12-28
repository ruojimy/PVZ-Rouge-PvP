"""Branch at a public plant pick in a fresh native ranked room. No deck edits, no train ingestion."""
from eval_league_r4 import *
from pathlib import Path
import random
import verify_and_collect_r4 as native

run=Path(sys.argv[1]).resolve()
base=int(sys.argv[2]); block=int(sys.argv[3])
assert 0<=block<12
out=run/'forks'
out.mkdir(exist_ok=True)
native.SCRATCH_ROOT=Path(load_json(run/'plan.json')['scratch'])/'forks'
(native.SCRATCH_ROOT/'isolated-user').mkdir(exist_ok=True,parents=True)
release=Path(load_json(PINNED)['release'])
doc_path=run/'league/shipped-r4.json'
if not doc_path.exists():doc_path=LEAGUE_DIR/'shipped-r4.json'
doc=load_json(doc_path)
cards=load_json(CATALOG_PATH)['cards']
keys=sorted(cards)
owners={k:v['side'] for k,v in cards.items()}
roles={k:plant_roles(m) for k,m in cards.items() if m['side']=='plant'}
sealed=set(load_json(SEALED_PATH)['seeds'])
groups=('repeat','metal','early')

def turn(room,st):
    a=st['action']
    s=a['side'];other='zombie' if s=='plant' else 'plant'
    legal=query_legal_offers(room,keys,owners,a)
    rank=py_rank_draft2(doc,s,a['stage'],a['kind']=='ban',st['decks'][s],st['decks'][other],st['bans'],legal)
    return legal,rank

def find(room,seed,group):
    assert seed in sealed
    st=room.ask('start',seed=seed,map='家院',weather='clear',night=False)
    prefix=[]
    while st['action'] is not None:
        a=st['action'];legal,rank=turn(room,st)
        own=st['decks']['plant'];enemy=st['decks']['zombie']
        if a['side']=='plant' and a['kind']!='ban' and a['category']!='secret' and len(legal)>1:
            have=lambda role:any(roles.get(k,{}).get(role) for k in own)
            ok={'repeat':have('big'),'metal':any(cards[k].get('metal') for k in enemy) and not have('magnet'),
                'early':len(own)>=2 and not have('small')}[group]
            if ok:
                priority={'repeat':['big','small','defense','burst'],'metal':['magnet','small','big','burst'],
                          'early':['small','big','defense','area']}[group]
                order=[k for k,_ in rank]
                rest=[k for k in legal if k not in order]
                random.Random(seed+len(prefix)).shuffle(rest)
                order+=rest
                branches={}
                for role in priority:
                    k=next((k for k in order if k in legal and roles.get(k,{}).get(role) and k not in branches.values()),None)
                    if k:branches[role]=k
                if priority[0] in branches and len(branches)>=2:
                    return dict(seed=seed,group=group,prefix=prefix,public=st['decks'],bans=st['bans'],legal=legal,branches=branches)
        chosen=coupled_gumbel_pick(seed,len(prefix),rank)
        assert chosen in legal
        st=room.ask('act',key=chosen)
        prefix.append(chosen)

def finish(room,case,choice,stream):
    seed=case['seed']
    st=room.ask('start',seed=seed,map='家院',weather='clear',night=False)
    for chosen in case['prefix']:
        st=room.ask('act',key=chosen)
    assert (st['decks'],st['bans'])==(case['public'],case['bans'])
    assert choice in turn(room,st)[0] and choice in case['legal']
    st=room.ask('act',key=choice)
    step=len(case['prefix'])+1
    while st['action'] is not None:
        legal,rank=turn(room,st)
        chosen=coupled_gumbel_pick(seed^(0x52A13 if stream else 0x762CF),step,rank)
        assert chosen in legal
        st=room.ask('act',key=chosen);step+=1
    if st.get('battle_error'):return None
    r=st['rules']
    assert r['build']==EXPECTED_VERSION and r['ranked'] and not r['extra_slot'] and r['plant_slots']==r['zombie_slots']==7
    assert len(st['history'])==30 and all(len(set(st['decks'][s]))==len(st['decks'][s])==7 for s in SIDES)
    return dict(seed=seed,map='家院',weather='clear',night=False,rules=r,decks=st['decks'],bans=st['bans'],draft_history=st['history'])

def prefix_case(ix):
    path=out/f'prefix-{ix:03d}'
    path.mkdir(exist_ok=True)
    room=NativeRoom(release,doc_path)
    try:
        group=groups[ix%3]
        f=path/'case.json'
        if not f.exists():
            for k in range(31):
                case=find(room,base+ix*31+k,group)
                if case:break
            if not case:
                atomic_json(path/'insufficient.json',dict(group=group,attempts=31))
                return
            atomic_json(f,case)
        case=load_json(f)
        for stream in (0,1):
            for role,key in case['branches'].items():
                res=path/f's{stream}-{role}.json'
                if res.exists():continue
                scene=finish(room,case,key,stream)
                rec=dict(group=group,idx=ix,stream=stream,role=role,choice=key,seed=case['seed'],split_role='diagnostic',scene=scene)
                if scene:rec['game']=run_cold_battle(release,scene,f'fork-{ix}-{role}-{stream}',record_deployments=True)
                else:rec['error']='native opening rejected'
                atomic_json(res,rec)
        print('prefix',ix,group,case['seed'],len(case['branches']),flush=True)
    finally:room.close()

with ThreadPoolExecutor(max_workers=3) as pool:
    list(pool.map(prefix_case,range(8*block,8*block+8)))
