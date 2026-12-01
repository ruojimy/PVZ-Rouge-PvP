from collect import *
from collections import defaultdict
import math
from paired_fit import collect as earlier
def novel():
    prior={(r['seed'],r['tick'],r['card']) for r in archive()+earlier('augment')}
    return [r for r in unique(new_rows()) if (r['seed'],r['tick'],r['card']) not in prior]
def measure():
    rows=novel();pairs=strict_pairs(rows);cards=Counter(rows[a]['card'] for a,b in pairs)
    return dict(novel_states=len(rows),novel_pairs=len(pairs),novel_cards=cards)
def late_window(p,sc):
    base=gzread(OUT/'receipts'/('collect-'+str(sc['seed'])+'.gz'))['data']['base']
    cf=config(sc);forced=native(p,sc,cf|{'path':[1]},limit=600)
    events=forced['study']['zombie']['events'];row=None
    if not events:assert forced['log_sha256']==base['digest']
    else:
        e=events[0];trace=native(p,sc,cf,limit=math.ceil(e['tick']/30)+1)
        original=trace['study']['zombie']['events'][0]
        assert original['choice']==0 and e['choice']==1 and e['actions'][1]['card']==sc['target']
        assert all(original[k]==e[k] for k in ['tick','prefix','features','actions'])
        if e['status']=='deployed':
            assert any(d['card']==sc['target'] and d['side']=='zombie' and abs(d['tick']-e['tick'])<=1 for d in forced['deployments'])
            row=dict(seed=sc['seed'],card=sc['target'],tick=e['tick'],prefix=e['prefix'],features=e['features'],source=e['actions'][1]['source'],
                before=base['regular'],after=result_at(forced['regular']),base_digest=base['digest'],deploy_digest=forced['log_sha256'],window=sc['start'])
        else:assert e['status']=='rejected'
    return dict(base=base,spawn=row,teacher=[])
def expand_if_needed():
    initialize();before=measure();threshold=6
    if before['novel_pairs']<threshold or len(before['novel_cards'])<2:
        dest=OUT/'additional-openings.gz'
        if not dest.exists():
            used=set()
            for f in (NIGHT/'drafts').glob('*.gz'):
                for sc in gzread(f):used.update(games.signatures(sc))
            for g in [gzread(OUT/'blind-openings.gz'),gzread(OLD/'extra-cohort.json.gz'),*gzread(OLD/'cohorts.json.gz').values()]:
                for sc in g:used.update(games.signatures(sc))
            for f in (TRANSFER/'openings').glob('*/opening.json'):used.update(games.signatures(read(f)))
            counts=Counter();scenes=[]
            def draft(i):
                return games.prepare.draft(i,RELEASE,games.HEADS,probabilities=(.29,.20,.15,.12,.09,.07,.05,.03),anchor_native=True)
            with ThreadPoolExecutor(2) as pool:
                for start in range(112600000,112610000,16):
                    for sc in pool.map(draft,range(start,start+16)):
                        if sc is None:continue
                        sig=games.signatures(sc)
                        available=[c for c in CARDS if c in sc['decks']['zombie'] and counts[c]<24]
                        if not available or not used.isdisjoint(sig):continue
                        c=min(available,key=lambda k:counts[k]);idx=counts[c];counts[c]+=1
                        scenes.append(dict(sc,target=c,start=[12,34,64,95][idx%4]));used.update(sig)
                    if len(scenes)==96:break
            assert len(scenes)==96;gzsave(dest,scenes)
        scenes=gzread(dest);stage('collect-extra',scenes,lambda p,sc:run_one(p,sc,True))
    # In a final training-only pass, balance baseline winners and look just before
    # a resolved game's ending. Neither ending times nor winners reach a policy.
    intermediate=measure()
    if intermediate['novel_pairs']<6 or len(intermediate['novel_cards'])<2:
        targeted=OUT/'endgame-openings.gz'
        if not targeted.exists():
            bins=defaultdict(list)
            for sc in gzread(OUT/'train-openings.gz'):
                base=gzread(OUT/'receipts'/('collect-'+str(sc['seed'])+'.gz'))['data']['base']
                if base['regular'] not in ('plant','zombie'):continue
                t=max(10,min(410,int(base['end'])-(36 if sc['seed']%2 else 70)))
                bins[(sc['target'],base['regular'])].append(dict(sc,start=t))
            chosen=[sc for group in bins.values() for sc in group[:16]]
            gzsave(targeted,chosen)
        stage('collect-endgame',gzread(targeted),late_window)
    rows=unique(new_rows());pairs=strict_pairs(rows)
    save(OUT/'coverage.json',dict(before=before,final=measure(),measured_states=len(rows),measured_pairs=len(pairs),
        measured_cards=dict(Counter(rows[a]['card'] for a,b in pairs)),extra_openings=96 if (OUT/'additional-openings.gz').exists() else 0,
        endgame_windows=len(gzread(OUT/'endgame-openings.gz')) if (OUT/'endgame-openings.gz').exists() else 0))

