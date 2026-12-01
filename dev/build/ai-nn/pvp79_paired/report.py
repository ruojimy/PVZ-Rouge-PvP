from setup_study import *
import games
from matches import config,play,brief
from paired_fit import collect,strict_pairs,ref,sign
from collections import Counter
from learn import predictions
from common import timestamp
from concurrent.futures import ThreadPoolExecutor
from scipy.stats import binomtest

def results(rows,key,side,basekey):
    n=len(rows)
    gained=sum(x[key]['regular']==side and x[basekey]['regular']!=side for x in rows)
    lost=sum(x[key]['regular']!=side and x[basekey]['regular']==side for x in rows)
    return dict(n=n,regular=dict(Counter(x[key]['regular'] for x in rows)),
        extended=dict(Counter(x[key]['extended'] for x in rows)),
        gained=gained,lost=lost,pair_p=float(binomtest(gained,gained+lost).pvalue) if gained+lost else 1.,
        acted=sum(any(a[1] for a in x[key]['actions'][side]) for x in rows),
        deployments=sum(x[key]['deploy'][side] for x in rows))

def main():
    games.initialize();games.WORK=WORK;groups=gzread(OUT/'cohorts.json.gz');report={}
    model=read(MODELS/'paired.json');assert sha(MODELS/'paired.json')==read(OUT/'fit.json')['sha256']
    def receipts(stage,group):
        return [gzread(OUT/'receipts'/(stage+'-'+str(s['seed'])+'.gz'))['result'] for s in groups[group]]
    match=receipts('match','match')
    foes={}
    for foe in match[0]:
        rows=[v[foe] for v in match]
        foes[foe]={k:results(rows,k,'plant','r22') for k in rows[0]}
        foes[foe]['final_vs_early']=results(rows,'plant-final','plant','plant-early')
    report['plant']=foes
    report['opponent_behavior_different_seeds']={a+' vs '+b:sum(x[a]['r22']['digest']!=x[b]['r22']['digest'] for x in match)
        for a,b in [('r22','macro'),('r22','zombie-final'),('macro','zombie-final')]}
    report['plant_version_behavior_different_seeds']={f:sum(x[f]['plant-early']['digest']!=x[f]['plant-final']['digest'] for x in match) for f in foes}
    nat=receipts('natural','match')
    report['natural_zombie']={k:results(nat,k,'zombie','r22') for k in nat[0]}
    report['natural_zombie']['new_vs_old']=results(nat,'new','zombie','old')
    fresh=collect('pair-blind')
    pairs=strict_pairs(fresh)
    def predicts(r):return predictions(model,{'features':r['features']})[0]>model['margin']
    indexed={sc['seed']:sc for sc in groups['pair-blind']}
    def confirm(i):
        row=fresh[i];sc=indexed[row['seed']]
        with games.corpus(sc) as p:
            g=play(p,sc,config('zombie',sc,'paired',row['window']))
        e=g['study']['zombie'][0];fire=int(predicts(row))
        assert e['prefix']==row['prefix'] and e['choice']==fire
        assert g['digest']==row['deploy_digest' if fire else 'base_digest']
        return ref(row)|{'choice':fire,'result':g['regular'],'digest':g['digest']}
    with ThreadPoolExecutor(8) as pool:
        verified=dict(zip((i for pr in pairs for i in pr),pool.map(confirm,[i for pr in pairs for i in pr])))
    report['blind_contrasts']=dict(seeds=len(groups['pair-blind']),deployed_states=len(fresh),strict_sign_counts=dict(Counter(sign(r) for r in fresh)),
        cards=dict(Counter(fresh[a]['card'] for a,b in pairs)),
        pairs=[{'positive':verified[a],'negative':verified[b]} for a,b in pairs],
        positive_correct=sum(bool(predicts(fresh[a])) for a,b in pairs),
        negative_correct=sum(not predicts(fresh[b]) for a,b in pairs),
        both_correct=sum(bool(predicts(fresh[a]) and not predicts(fresh[b])) for a,b in pairs),
        all_scorable_states_model_wins=sum((r['after'] if predicts(r) else r['before'])=='zombie' for r in fresh),
        all_scorable_states_baseline_wins=sum(r['before']=='zombie' for r in fresh))
    diag={}
    for label in ['blind-b-002','blind-b-007']:
        sc=read(TRANSFER/'openings'/label/'opening.json')
        with games.corpus(sc) as p:
            variants={}
            for name,m,path in [('base',None,[]),('immediate',None,[1]),('old','zombie-final',[]),('new','paired',[])]:
                g=play(p,sc,config('zombie',sc,m,0)|{'path':path})
                e=g['study']['zombie'][0]
                variants[name]=dict(tick=e['tick'],card=e['actions'][1]['card'],prefix=e['prefix'],choice=e['choice'],status=e['status'],regular=g['regular'],extended=g['extended'])
            assert len({v['prefix'] for v in variants.values()})==1
        diag[sc['seed']]=variants
    report['known_sled_diagnostic']=diag
    report['time']=timestamp()
    assert not list(WORK.iterdir())
    save(OUT/'results.json',report)
if __name__=='__main__':main()

