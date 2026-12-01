from study import *
from matches import config
from learn import choose
def main():
    initialize()
    groups=gzread(OLD/'cohorts.json.gz')['match']+gzread(OLD/'extra-cohort.json.gz')
    cases=[];sources={}
    for sc in groups:
        seed=sc['seed']
        match=OLD/'receipts'/('match-'+str(seed)+'.gz')
        data=gzread(match)['result'] if match.exists() else gzread(OLD/'receipts'/('extra-'+str(seed)+'.gz'))['plant']
        a=data['zombie-final']
        if a['r22']['regular']=='plant' and a['plant-final']['regular']!='plant':
            cases.append(sc);sources[seed]=a
    assert len(cases)==3
    def one(p,sc):
        src=sources[sc['seed']];weights=read(MODELS/'plant-final.json')
        def run(model=False,path=()):
            cf=config('plant',sc,'plant-final' if model else None)
            cf.update(opponent=config('zombie',sc,'zombie-final'),path=path)
            f=native(p,sc,cf,bin=OLD/'build/Release/event_match.exe',tele=True)
            ev=f['study']['plant']['events']
            assert all(a['choice']==choose(weights,a) for a in ev) if model else all(a['choice']==(path[i] if i<len(path) else 0) for i,a in enumerate(ev))
            out=compact(f)
            out['events']=[{k:e[k] for k in ['tick','prefix','choice','status','actions','features']} for e in ev]
            out['deployments']=f['deployments']
            out['timeline']=[x for x in f['activity'] if x['kind']=='plan' and x['side']=='plant']
            return out
        base=run();final=run(True)
        assert base['digest']==src['r22']['digest'] and final['digest']==src['plant-final']['digest']
        first=final['events'][0]['choice']
        first_only=run(path=[first])
        second=choose(weights,base['events'][1]) if len(base['events'])>1 else 0
        second_only=run(path=[0,second]) if second else base
        assert len({q['events'][0]['prefix'] for q in [base,final,first_only,second_only]})==1
        assert final['events'][1]['prefix']==first_only['events'][1]['prefix']
        if len(base['events'])>1:assert base['events'][1]['prefix']==second_only['events'][1]['prefix']
        return {'r22':base,'final':final,'first_only':first_only,'second_only':second_only}
    stage('plant',cases,one,3)
if __name__=='__main__':main()

