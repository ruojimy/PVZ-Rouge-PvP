from collect import *
from fit_models import teacher_data,fidelity
from paired_fit import ref
from scipy.stats import binomtest
def main():
    scenes=gzread(OUT/'blind-openings.gz')
    ss=[gzread(OUT/'receipts'/('blind-'+str(s['seed'])+'.gz'))['data'] for s in scenes]
    fit=read(OUT/'fit.json'); models=read(OUT/'flags.json')
    data={};r22='r22'
    for group,items in [('all',ss),('no_sled',[s for s,c in zip(ss,scenes) if SLED not in c['decks']['zombie']]),
                         ('sled',[s for s,c in zip(ss,scenes) if SLED in c['decks']['zombie']])]:
        group_scores={}
        for pol in ss[0]['matrix']:
            arm=[s['matrix'][pol] for s in items]
            gains=sum(g['regular']=='zombie' and s['matrix'][r22]['regular']!='zombie' for g,s in zip(arm,items))
            losses=sum(g['regular']!='zombie' and s['matrix'][r22]['regular']=='zombie' for g,s in zip(arm,items))
            group_scores[pol]=dict(n=len(items),regular=dict(Counter(g['regular'] for g in arm)),extended=dict(Counter(g['extended'] for g in arm)),
                gains=gains,losses=losses,paired_p=float(binomtest(gains,gains+losses).pvalue) if gains+losses else 1.,
                deployments=sum(g['deploy'].get('zombie',0) for g in arm),spawn_acted=sum(any(e[1]==1 and e[2]=='deployed' for e in g['spawn']) for g in arm),
                split_openings=sum(g['splits']>0 for g in arm),verified_decisions=sum(g['verified'] for g in arm),
                different_digests=sum(g['digest']!=s['matrix']['r22']['digest'] for g,s in zip(arm,items)))
        data[group]=group_scores
    branch=[s['branch'] for s in ss if s['branch']]
    pr=strict_pairs(branch)
    nrows=unique(new_rows());pairs=strict_pairs(nrows)
    plant={}
    for f in sorted((OUT/'receipts').glob('plant-*.gz')):
        d=gzread(f);records={}
        for k,g in d['data'].items():
            es=g['events']
            records[k]=dict(regular=g['regular'],extended=g['extended'],end=g['end'],digest=g['digest'],
                events=[dict(seconds=e['tick']/30,choice=e['choice'],option=e['actions'][e['choice']],status=e['status'],prefix=e['prefix'],
                    next_plant_deployments=[v for v in g['deployments'] if v['side']=='plant' and e['tick']<=v['tick']<e['tick']+600][:4]) for e in es])
        plant[str(d['seed'])]=records
    save(OUT/'plant-review.json',plant)
    save(OUT/'results.json',dict(time=timestamp(),official=VERSION,freeze=fit['flags'],scores=data,
        teacher_blind=fidelity(models,teacher_data([row for z in ss for row in z['teacher']])),
        blind_branches=len(branch),blind_pairs=[{'pos':ref(branch[a])|{'choice':branch[a]['prediction']},'neg':ref(branch[b])|{'choice':branch[b]['prediction']}} for a,b in pr],
        new_training_pairs=[{'pos':ref(nrows[a]),'neg':ref(nrows[b])} for a,b in pairs],fresh_train=read(OUT/'collection.json')))
if __name__=='__main__':main()

