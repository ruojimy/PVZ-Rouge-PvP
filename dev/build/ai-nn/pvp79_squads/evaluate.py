from collect import *
from learn import choose
def main():
    initialize();freeze=read(OUT/'fit.json');test=gzread(OUT/'blind-openings.gz')
    assert sha(BINARY)==freeze['runner'] and sha(OUT/'flags.json')==freeze['flags'] and sha(OUT/'spawn.json')==freeze['spawn']
    assert sha(OUT/'blind-openings.gz')==freeze['blind_hash']
    unit=read(OUT/'spawn.json')
    first={sc['seed'] for sc in test[:2]}
    def one(p,sc):
        data={};branch=None;teacher=[]
        for name,spawn,flags in [('r22',False,False),('spawn',True,False),('flags',False,True),('both',True,True)]:
            cf=config(sc,model=OUT/'spawn.json' if spawn else None)
            if flags:cf['squad_model']=str(OUT/'flags.json')
            if name=='r22':cf['teacher']=True
            f=native(p,sc,cf);g=compact(f);ev=f['study']['zombie']['events']
            if spawn:assert all(choose(unit,e)==e['choice'] for e in ev)
            for e in ev:
                if e['choice']==1:
                    assert e['actions'][1]['card']==sc['target'] and (e['status']=='rejected' or
                        any(d['side']=='zombie' and d['card']==sc['target'] and abs(e['tick']-d['tick'])<=1 for d in f['deployments']))
            sq=f['squads'];assert sq['verified']==sq['splits']
            data[name]=g|dict(splits=sq['splits'],checks=sq['checks'],verified=sq['verified'],blocked=sq['blocked'],examples=sq['actions'],
                spawn=[[e['tick'],e['choice'],e['status']] for e in ev])
            if name=='r22':
                teacher=sq['rows']
                if sc['seed'] in first:
                    old=native(p,sc,{'side':'off','path':[],'start':0},bin=OLD/'build/Release/event_match.exe')
                    assert compact(old)==g
                if ev:
                    e=ev[0]
                    alt=native(p,sc,config(sc)|{'path':[1]},limit=600)
                    j=alt['study']['zombie']['events'][0]
                    assert all(e[k]==j[k] for k in ['tick','prefix','actions','features'])
                    if j['status']=='deployed':
                        assert any(d['side']=='zombie' and d['card']==sc['target'] and abs(e['tick']-d['tick'])<=1 for d in alt['deployments'])
                        branch=dict(seed=sc['seed'],tick=e['tick'],card=sc['target'],prefix=e['prefix'],features=e['features'],
                            before=g['regular'],after=result_at(alt['regular']),window=sc['start'],prediction=choose(unit,e))
        if branch:
            assert data['spawn']['regular']==(branch['after'] if branch['prediction'] else branch['before'])
        return {'matrix':data,'branch':branch,'teacher':teacher}
    stage('blind',test,one)
if __name__=='__main__':main()

