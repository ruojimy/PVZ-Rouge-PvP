"""Paired PvP80 combat policy gradients and an independent draft × combat test."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

import numpy as np
import experiment as e
from experiment import games, read, save, sha, get, write_receipt, timestamp
from pace import DEST, map_jobs, phase, supervise
from build_fast_room import EXE
from fit import combat_parts, metrics

ROOT=DEST/'combat'
RECEIPTS=ROOT/'receipts'
MODELS=ROOT/'models'
TRAIN_COUNT=32
BLIND_COUNT=16
PLANT_TRAIN=186810000
BLIND_START=186830000
PERTURBATION=.75

def plan():
    for path in (ROOT,RECEIPTS,MODELS):
        path.mkdir(parents=True,exist_ok=True)
    design=dict(release=e.VERSION,parent=sha(e.SHIPPED),room=sha(EXE),train_per_seat=TRAIN_COUNT,blind_per_seat=BLIND_COUNT,
        train='Four orthogonal central differences, eight seeds per direction, four per opponent. Run both signs from the identical real cold opening.',
        sources='48 admitted openings from the concurrent draft training split only. For plant vs r22 use 16 fresh openings drafted by native r22 zombies.',
        train_seed=PLANT_TRAIN,blind_seed=BLIND_START,limits=[600,1200],reserve_step=1000000,
        update='Use terminal outcomes, penalize regular timeouts, damp coordinates where opposing cohorts disagree; cap each update at 0.42.',
        blind='16 new seeds per focal seat, eight per full opponent, half greedy and half sampled. Plants: incumbent vs updated combat. Zombies: incumbent, draft, combat, joint.',
        heads='Plant action scores and threshold; zombie deployment, split, red and blue flag assignment and unit allocation. Opposing network fixed to shipped in every arm.')
    path=ROOT/'plan.json'
    if path.exists():assert read(path)==design
    else:save(path,design)
    cross=dict(seeds='Reuse the 16 combat blind seeds with two neural seats, eight from each side. No training or selection uses these games.',
        arms=['shipped','plant','zombie','all_three'],
        method='Cross the frozen plant combat update with the frozen zombie draft and combat update. Replay only missing cells; if a new deck fails native admission, rerun all four cells on a matched reserve.',
        reserve_offset=9000000)
    cross_path=ROOT/'crossplay-plan.json'
    if cross_path.exists():assert read(cross_path)==cross
    else:save(cross_path,cross)
    return path

def receipt(label,run):
    path=RECEIPTS/(label+'.gz')
    if path.exists():
        row=get(path)
        assert row['label']==label
        return row
    row=run()
    row['label']=label
    write_receipt(path,row)
    return row

def emit_package(path,side,parameters,draft=None):
    parts=combat_parts(path.parent,path.stem,side,parameters)
    if draft is not None:parts['draft']=draft
    revision='pvp80-combat-'+path.stem
    package=dict(e.PROFILE,revision=revision,training_parent_policy_sha256=sha(e.SHIPPED))
    package['origin_sha256']=dict(e.PROFILE['origin_sha256'])
    for key,part in parts.items():
        package[key]=read(part)
        package['origin_sha256'][key]=sha(part)
    save(path,package)
    return path,revision

def native_openings(seed,bundles,side,foe,style):
    from gpu_draft import qualified_scorer
    scorer=qualified_scorer()
    pure=[e.opposite(side)] if foe=='r22' else []
    rejected=[]
    for attempt in range(8):
        actual=seed+attempt*1000000
        cohort={}
        for name,(bundle,heads) in bundles.items():
            sc,err=e.draft_api.draft(actual,bundle,heads,pure,style,fast_room=EXE,gpu_ranker=scorer)
            if err:
                rejected.append(dict(seed=actual,arm=name,reason=err))
                break
            cohort[name]=sc
        else:
            assert len({sc['terrain_hash'] for sc in cohort.values()})==1
            return cohort,rejected
    raise ValueError(('no admitted matched opening',seed,rejected))

def training_opening(side,i,foe):
    if side=='plant' and foe=='r22':
        openings,rejected=native_openings(PLANT_TRAIN+i,{'base':e.BASE},side,foe,'top8')
        return openings['base'],None,rejected
    index=i if side=='zombie' else 64+i
    for attempt in range(8):
        paths=[DEST/'receipts'/f'train-{index:03}-{arm}-{attempt}.gz' for arm in (0,1)]
        rows=[get(path) for path in paths]
        if all(r['admitted'] for r in rows):
            arm=(i//2)%2
            row=rows[arm]
            assert row['foe']==foe and row['split']=='train' and row['i']==index
            return row['opening'],dict(receipt=row['label'],sha256=sha(paths[arm])),[]
    raise ValueError(('missing admitted training pair',index))

def value(g,side):
    if g['regular']==side:return 1+.10*(1-min(600,g['end'])/600)
    if g['regular']==e.opposite(side):return -.85
    if g['regular']=='D':return -.75
    assert g['regular']=='T'
    return -.90 if g['extended']==side else -1.05

def train_cell(side,i,packages):
    def run():
        axis=i//8
        foe='r22' if i%2==0 else 'shipped'
        sc,source,rejected=training_opening(side,i,foe)
        pure=e.opposite(side) if foe=='r22' else ''
        results={}
        with games.corpus(sc) as cold:
            for arm,(path,revision) in packages[side,axis].items():
                results[arm]=e.game(cold,sc,path,pure,1200,expected_revision=revision)
        return dict(i=i,side=side,axis=axis,foe=foe,opening=sc,source=source,rejected=rejected,results=results)
    return receipt(f'train-{side}-{i:02}',run)

def fit_combat(rows):
    frozen=ROOT/'freeze.json'
    if frozen.exists():
        result=read(frozen)
        assert all(sha(MODELS/(key+'.json'))==result['packages'][key] for key in result['packages'])
        return result
    weights={};details={}
    for side in e.SIDES:
        gradients=[]
        side_rows=[r for r in rows if r['side']==side]
        for foe in ('r22','shipped'):
            differences=[]
            for axis in range(4):
                cells=[r for r in side_rows if r['foe']==foe and r['axis']==axis]
                assert len(cells)==4
                differences.append(np.mean([(value(r['results']['plus'],side)-value(r['results']['minus'],side))/(2*PERTURBATION) for r in cells]))
            gradients.append(e.weights.H.T@differences/4)
        step=np.mean(gradients,axis=0)*np.where(gradients[0]*gradients[1]<0,.25,1.)
        step=.42*step/max(.12,float(np.max(abs(step))))
        weights[side]=step.tolist()
        emit_package(MODELS/(side+'.json'),side,step)
        details[side]=dict(opponent_gradients=np.asarray(gradients).tolist(),
            changed_winners=sum(r['results']['minus']['regular']!=r['results']['plus']['regular'] for r in side_rows),
            changed_logs=sum(r['results']['minus']['digest']!=r['results']['plus']['digest'] for r in side_rows))
    draft=DEST/'models/ranked-fast-heads.json'
    draft_freeze=read(DEST/'freeze.json')
    assert sha(draft)==draft_freeze['draft']
    emit_package(MODELS/'zombie-joint.json','zombie',weights['zombie'],draft)
    plant=read(MODELS/'plant.json')
    combined=read(MODELS/'zombie-joint.json')
    combined.update(plant=plant['plant'],revision='pvp80-all-three-02')
    combined['origin_sha256']['plant']=plant['origin_sha256']['plant']
    save(MODELS/'combined.json',combined)
    names=['plant','zombie','zombie-joint','combined']
    result=dict(time=timestamp(),plan=sha(ROOT/'plan.json'),parent=sha(e.SHIPPED),parameters=weights,
        crossplay_plan=sha(ROOT/'crossplay-plan.json'),
        training=details,packages={k:sha(MODELS/(k+'.json')) for k in names},draft=draft_freeze['policy'],
        receipts={r['label']:sha(RECEIPTS/(r['label']+'.gz')) for r in rows})
    save(frozen,result)
    return result

def blind_cell(side,i,new_draft,packages):
    def run():
        foe='r22' if i%2==0 else 'shipped'
        style='greedy' if i%4<2 else 'top8'
        bundles={'base':e.BASE}
        arms={'base':['shipped','combat']}
        if side=='zombie':
            bundles['new']=new_draft
            arms['new']=['draft','joint']
        seed=BLIND_START+100*e.SIDES.index(side)+i
        opens,rejected=native_openings(seed,bundles,side,foe,style)
        pure=e.opposite(side) if foe=='r22' else ''
        outcomes={};checks={}
        for deck,sc in opens.items():
            with games.corpus(sc) as cold:
                for arm in arms[deck]:
                    path,revision=packages[side,arm]
                    g=e.game(cold,sc,path,pure,1200,expected_revision=revision)
                    outcomes[arm]=g
                    if i==1 and arm==('combat' if side=='plant' else 'joint'):
                        from verify import full_package_draft
                        full_package_draft(sc,path)
                        checks[arm]=e.game(cold,sc,path,'',1200,reference=True)
                        assert checks[arm]==g['digest']
        return dict(side=side,foe=foe,style=style,i=i,seed=opens['base']['seed'],openings=opens,rejected=rejected,
            results=outcomes,reference=checks)
    return receipt(f'blind-{side}-{i:02}',run)

def crossplay(blind,new_draft,width):
    cohort=[r for r in blind if r['foe']=='shipped']
    assert len(cohort)==16
    profile_paths={'shipped':e.SHIPPED,'plant':MODELS/'plant.json','zombie':MODELS/'zombie-joint.json','all_three':MODELS/'combined.json'}
    profiles={k:(p,read(p)['revision']) for k,p in profile_paths.items()}
    def cell(r):
        def run():
            seed=r['seed'];style=r['style'];opens=dict(r['openings']);rejected=[]
            outcomes={'shipped':r['results']['shipped']}
            if r['side']=='plant':
                outcomes['plant']=r['results']['combat']
                from gpu_draft import qualified_scorer
                sc,err=e.draft_api.draft(seed,*new_draft,[],style,fast_room=EXE,gpu_ranker=qualified_scorer())
                if err:
                    opens,extra=native_openings(seed+9000000,{'base':e.BASE,'new':new_draft},'plant','shipped',style)
                    rejected=[dict(seed=seed,arm='new',reason=err)]+extra
                    outcomes={}
                else:opens['new']=sc
            else:outcomes['zombie']=r['results']['joint']
            assert opens['new']['seed']==opens['base']['seed'] and opens['new']['terrain_hash']==opens['base']['terrain_hash']
            reused=list(outcomes);check=None
            for deck,arms in [('base',('shipped','plant')),('new',('zombie','all_three'))]:
                missing=[arm for arm in arms if arm not in outcomes]
                if not missing:continue
                sc=opens[deck]
                with games.corpus(sc) as cold:
                    for arm in missing:
                        path,revision=profiles[arm]
                        outcomes[arm]=e.game(cold,sc,path,'',1200,expected_revision=revision)
                        if arm=='all_three' and r['side']=='plant' and r['i']==1:
                            from verify import full_package_draft
                            full_package_draft(sc,path)
                            check=e.game(cold,sc,path,'',1200,reference=True)
                            assert check==outcomes[arm]['digest']
            return dict(seed=opens['base']['seed'],source=r['label'],style=style,openings=opens,
                results=outcomes,reused=reused,rejected=rejected,reference=check)
        return receipt('cross-'+r['side']+f"-{r['i']:02}",run)
    phase('three-head-crossplay',width)
    rows=map_jobs(cell,[(r,) for r in cohort],width)
    assert len({r['seed'] for r in rows})==len(rows)
    return dict(seeds=len(rows),logical_matches=4*len(rows),physical_matches=sum(4-len(r['reused']) for r in rows),
        regular={a:{s:sum(r['results'][a]['regular']==s for r in rows) for s in ('plant','zombie','D','T')} for a in profiles},
        comparisons={
            'plant_vs_shipped_zombie':metrics(rows,'plant','plant','shipped'),
            'plant_vs_updated_zombie':metrics(rows,'plant','all_three','zombie'),
            'zombie_vs_shipped_plant':metrics(rows,'zombie','zombie','shipped'),
            'zombie_vs_updated_plant':metrics(rows,'zombie','all_three','plant')},
        native_reference_matches=sum(r['reference'] is not None for r in rows),
        reserve_seeds=[r['seed'] for r in rows if r['rejected']])

def run():
    e.prepare();design=plan()
    assert sha(EXE)==read(DEST/'room/build.json')['exe']
    from cool_pool import width as runtime_width
    width=runtime_width(read(DEST/'full-speed.json')['workers'])
    battle_width=runtime_width(read(DEST/'speed.json')['workers'])
    jobs=[(side,i) for i in range(TRAIN_COUNT) for side in e.SIDES]
    # Long native-r22 zombie drafts go first so short paired battles can fill the tail.
    jobs.sort(key=lambda job:not (job[0]=='plant' and job[1]%2==0))
    phase('combat-paired-training',battle_width)
    with TemporaryDirectory(prefix='pair-policies-',dir=e.WORK) as temp:
        folder=Path(temp)
        assert folder.resolve().parent==e.WORK.resolve()
        packages={}
        for side in e.SIDES:
            for axis,direction in enumerate(e.weights.H):
                packages[side,axis]={arm:emit_package(folder/f'{side}-{axis}-{arm}.json',side,sign*PERTURBATION*direction)
                                     for arm,sign in [('minus',-1),('plus',1)]}
        rows=map_jobs(lambda s,i:train_cell(s,i,packages),jobs,battle_width)
    freeze=fit_combat(rows)
    assert freeze['plan']==sha(design)
    draft=DEST/'models/ranked-fast-heads.json'
    new_draft=(draft,games.prepare.load_heads(draft))
    paths={(s,'shipped'):e.SHIPPED for s in e.SIDES}
    paths.update({(s,'combat'):MODELS/(s+'.json') for s in e.SIDES})
    paths['zombie','draft']=DEST/'models/seat-policy-v1.json'
    paths['zombie','joint']=MODELS/'zombie-joint.json'
    assert sha(paths['zombie','draft'])==freeze['draft']
    packages={k:(p,read(p)['revision']) for k,p in paths.items()}
    phase('combat-and-joint-blind',width)
    items=[(s,i) for i in range(BLIND_COUNT) for s in e.SIDES]
    items.sort(key=lambda job:job[1]%2)
    blind=map_jobs(lambda s,i:blind_cell(s,i,new_draft,packages),items,width)
    train_seeds={r['opening']['seed'] for r in rows};blind_seeds={r['seed'] for r in blind}
    assert len(train_seeds)==len(rows) and len(blind_seeds)==len(blind) and train_seeds.isdisjoint(blind_seeds)
    other_seeds={get(p)['seed'] for p in (DEST/'receipts').glob('*.gz')}
    assert blind_seeds.isdisjoint(other_seeds)
    for r in rows+blind:
        for sc in ([r['opening']] if 'opening' in r else r['openings'].values()):
            assert len(sc['draft_history'])==30 and sc['rules']['ranked'] and sc['rules']['build']==e.VERSION
            assert all(sc['rules'][s+'_slots']==len(sc['decks'][s])==7 for s in e.SIDES)
    scores={}
    for side in e.SIDES:
        cohort=[r for r in blind if r['side']==side]
        scores[side]={}
        for foe,group in [('all',cohort)]+[(k,[r for r in cohort if r['foe']==k]) for k in ('r22','shipped')]:
            scores[side][foe]={arm:metrics(group,side,arm,'shipped') for arm in cohort[0]['results']}
            if side=='zombie':scores[side][foe]['joint_vs_draft']=metrics(group,side,'joint','draft')
    assert freeze['crossplay_plan']==sha(ROOT/'crossplay-plan.json')
    crossed=crossplay(blind,new_draft,battle_width)
    from gpu_draft import save_runtime
    save_runtime()
    if e.NATIVE_BUDGET is not None:
        save(ROOT/'native-budget.json',dict(time=timestamp(),**e.NATIVE_BUDGET.stats()))
    save(ROOT/'results.json',dict(time=timestamp(),freeze=sha(ROOT/'freeze.json'),scores=scores,training=freeze['training'],
        independent_seeds=len(blind_seeds),training_matches=2*len(rows),blind_matches=sum(len(r['results']) for r in blind),
        crossplay=crossed,
        native_reference_matches=sum(len(r['reference']) for r in blind),reused_training_openings=sum(r['source'] is not None for r in rows),
        training_workers=battle_width,blind_workers=width))
    print(timestamp(),'completed both combat seats and joint blind',flush=True)

if __name__=='__main__':
    if '--plan' in sys.argv:plan()
    elif '--worker' in sys.argv:
        if sys.stdin.buffer.read(1)==b'G':run()
    else:supervise('combat_followup.py','combat')
