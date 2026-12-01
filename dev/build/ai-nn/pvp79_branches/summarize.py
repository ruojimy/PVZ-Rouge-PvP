"""Reduce command receipts to same-opening paired scores and hindsight diagnostics."""
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
import numpy as np

from build_native import dump, sha
from learn import choose, predictions, rows_for, utility
from run_games import SIDES, receipt, read
from study_paths import BASE, OUT, BINARY


def value(game, side):
    return {'T':'T','D':'D',side:'W'}.get(game['regular'],'L')


def event_for(game, side, tick):
    return next(e for e in game['study'][side]['events'] if e['tick']==tick)


def branch_summary(labels, side, model):
    rows=rows_for(labels,side)
    bases={label:read(receipt(label,'r22','both','trace')) for label in labels}
    events_by_opening=Counter(r['label'] for r in rows)
    arms=defaultdict(Counter)
    effect_by_execution=defaultdict(Counter)
    opportunity_by_label=defaultdict(list)
    captures=set()
    paired_nonzero=0
    availability=Counter()
    signals=Counter()
    scored=Counter()
    predicted=defaultdict(list)
    first_covering={k:{} for k in (1,2,3)}
    for r in rows:
        ev=r['event']; label=r['label']; b=bases[label]; opts=r['arms']
        for key in opts: assert ev['actions'][key]['legal']
        availability['both' if 1 in opts and 3 in opts else 'immediate_only' if 1 in opts else 'forward_or_defense_only']+=1
        selected=choose(model,ev)
        scores=predictions(model,ev)
        gain={k:utility(a,side)-utility(b,side) for k,a in opts.items()}
        best=max(gain.values())
        scored['any_utility_advantage']+=best>0
        scored['captured_best_given_advantage']+=best>0 and gain[selected]==best
        scored['captured_any_given_advantage']+=best>0 and gain[selected]>0
        scored['selected_nonbaseline']+=selected!=0
        scored['selected_harm']+=gain[selected]<0
        wins=[k for k,a in opts.items() if value(a,side)=='W']
        if value(b,side)!='W' and wins:
            scored['regular_win_opportunity_states']+=1
            scored['regular_win_captured_states']+=selected in wins
            if selected in wins:captures.add(label)
            for k in wins:
                outcome=event_for(opts[k],side,ev['tick'])
                opportunity_by_label[label].append({
                    'seed':b['seed'],'seconds':round(ev['tick']/30,2),'option':k,
                    'from':value(b,side),'card':ev['actions'][k]['card'],'source':ev['actions'][k]['source'],
                    'status':outcome['status'],'built':bool(outcome.get('built')),'spawned':bool(outcome.get('spawned')),
                    'new_grave':outcome.get('grave_id'),'student_choice_on_baseline':selected})
        signals[ev['signal']]+=1
        for k,a in opts.items():
            if not k:continue
            first_covering[k].setdefault(label,a)
            category='improved' if gain[k]>0 else 'harmed' if gain[k]<0 else 'unchanged'
            predicted[f'{k}_{category}'].append(scores[k-1])
            oe=event_for(a,side,ev['tick'])
            for key in ('prefix','features','actions','signal'):assert ev[key]==oe[key]
            assert oe['choice']==k and a['study'][side]['interventions']==1
            n=arms[k]; n['branches']+=1; n['utility_changed']+=gain[k]!=0
            n['gain']+=gain[k]>0; n['harm']+=gain[k]<0
            n['added_regular_win']+=value(b,side)!='W' and value(a,side)=='W'
            n['lost_regular_win']+=value(b,side)=='W' and value(a,side)!='W'
            n['status_'+oe['status']]+=1;n['built']+=bool(oe.get('built'));n['spawned']+=bool(oe.get('spawned'))
            act=effect_by_execution[f"{k}_{oe['status']}"]
            act['branches']+=1;act['added_regular_win']+=value(b,side)!='W' and value(a,side)=='W'
            act['lost_regular_win']+=value(b,side)=='W' and value(a,side)!='W'
            paired_nonzero+=gain[k]!=0
    fixed={}
    for k,selected_by_label in first_covering.items():
        transitions=Counter()
        for label,b in bases.items():
            a=selected_by_label.get(label,b)
            transitions[value(b,side)+'>'+value(a,side)]+=1
        fixed[k]={'attempted_openings':len(selected_by_label),'transitions':dict(transitions),
                  'regular_win_delta':sum(int(v[-1]=='W')*n-int(v[0]=='W')*n for v,n in transitions.items())}
    return {'openings':len(labels),'eligible_openings':len(events_by_opening),'decision_states':len(rows),
            'baseline_regular':dict(Counter(value(b,side) for b in bases.values())),
            'after_timeout':dict(Counter(b['extended'] for b in bases.values() if b['regular']=='T')),
            'availability':dict(availability),'signal_masks':dict(signals),
            'paired_alternatives':sum(c['branches'] for c in arms.values()),'changed_utility':paired_nonzero,
            'by_action':dict(arms),'effect_by_execution':dict(effect_by_execution),
            'hindsight_extra_winnable_openings':len(opportunity_by_label),
            'hindsight_wins_selected_on_baseline_openings':len(captures),
            'positive_regular_forks_per_opening':dict(opportunity_by_label),'offline_policy_states':dict(scored),
            'frozen_score_by_observed_branch_gain':{k:{'n':len(v),'mean':round(float(np.mean(v)),3),
                'median':round(float(np.median(v)),3)} for k,v in predicted.items()},
            'first_admissible_fixed_action_per_opening':fixed}


def interval(deltas):
    groups=np.asarray([np.mean(v) for v in deltas.values()],dtype=float)
    rng=np.random.default_rng(7904)
    boot=groups[rng.integers(0,len(groups),size=(12000,len(groups)))].mean(axis=1)
    return [round(float(x),5) for x in np.quantile(boot,[.025,.975])]


def policy_summary(labels, side, mode, foes, catalog):
    baseline_score=Counter(); student_score=Counter(); transitions=Counter()
    same_log=0; observed=0; duplicate=0; changed_games=0; post_timeout=[Counter(),Counter()]
    events=Counter(); choices=Counter(); native_status=Counter()
    base_usage=Counter(); player_usage=Counter(); paired=[0.,0.]; both_time=0.
    clustered=defaultdict(list); examples=[]
    distinct_baseline_opponents=0
    def kinds(game,cut):
        out=Counter()
        for it in game['deployments']:
            if it['side']!=side or it['tick']>cut:continue
            card=catalog.get(it['card'],{})
            k=('grave' if card.get('behavior')=='grave' else 'troop') if side=='zombie' else ('producer' if card.get('producer') else 'other')
            out[k]+=1
        return out
    for label in labels:
        seen=set(); base_seen=set()
        for foe in foes:
            b=read(receipt(label,foe,'both','trace'));a=read(receipt(label,foe,side,mode))
            assert a['student_sha256']==sha(OUT/('student-'+side+'.json'))
            observed+=1; key=(b['digest'],a['digest'])
            base_seen.add(b['digest'])
            if key in seen:duplicate+=1;continue
            seen.add(key);same_log+=b['digest']==a['digest']
            before,after=value(b,side),value(a,side)
            clustered[label].append(int(after=='W')-int(before=='W'))
            baseline_score[before]+=1;student_score[after]+=1;transitions[before+'>'+after]+=1
            for i,g in enumerate((b,a)):
                if g['regular']=='T':post_timeout[i][g['extended']]+=1
                paired[i]+=min(600.,g['seconds'])
            common_time=min(600.,b['seconds'],a['seconds']); both_time+=common_time
            base_usage.update(kinds(b,round(common_time*30)));player_usage.update(kinds(a,round(common_time*30)))
            st=a['study'][side]; changed_games+=st['interventions']>0
            events['decisions']+=len(st['events']); events['interventions']+=st['interventions']
            intervention_no=0
            for e in st['events']:
                choices[e['choice']]+=1
                if e['choice']:
                    intervention_no+=1
                    events['after_first_intervention']+=intervention_no>1
                    events['interventions_after_300s']+=e['tick']>9000
                    native_status[e['status']]+=1
                    events['forward_built']+=bool(e.get('built'));events['forward_spawned']+=bool(e.get('spawned'))
            if before!=after:
                examples.append({'opening':label,'seed':b['seed'],'opponent':foe,'transition':before+'>'+after,
                                 'interventions':st['interventions'],'actions':[{
                                     'seconds':round(e['tick']/30,2),'choice':e['choice'],
                                     'card':e['actions'][e['choice']]['card'],'source':e['actions'][e['choice']]['source'],
                                     'status':e['status']} for e in st['events'] if e['choice']]})
        distinct_baseline_opponents+=len(base_seen)
    n=observed-duplicate
    return {'openings':len(labels),'nominal_pairs':observed,'unique_pairs':n,'same_opening_duplicate_pairs':duplicate,
            'unique_baseline_logs_within_opening':distinct_baseline_opponents,
            'baseline':dict(baseline_score),'student':dict(student_score),'transitions':dict(transitions),
            'normal_win_delta_count':student_score['W']-baseline_score['W'],
            'mean_opening_delta':round(float(np.mean([np.mean(v) for v in clustered.values()])),5),
            'opening_cluster_bootstrap_95_percentile':interval(clustered),
            'same_transcript_as_baseline':same_log,'games_with_intervention':changed_games,
            'events':dict(events),'choices':dict(choices),'intervention_status':dict(native_status),
            'common_window_deployments':[dict(base_usage),dict(player_usage)],'paired_window_seconds':round(both_time,2),
            'mean_seconds_capped_at_600':[round(v/n,2) for v in paired],
            'extended_outcomes_for_timeouts':[dict(c) for c in post_timeout],'examples':examples}


def main():
    splits=read(BASE/'splits.json')
    catalog=read(BASE/'native-cards.json')
    freeze=read(OUT/'freeze.json')
    assert freeze['native_binary_sha256']==sha(BINARY)
    assert all(sha(OUT/p)==h for p,h in freeze['fit_input_hashes'].items())
    assert all(Path(p).parts[1].startswith('train-') for p in freeze['fit_input_hashes'])
    out={'regular_cutoff_seconds':600,'extended_cutoff_seconds':1200,'branches':{},'policy':{},'decks':{}}
    blind=splits['blind-a']+splits['blind-b']
    for group,labels in [('development',splits['train']),('blind',blind)]:
        out['decks'][group]={}
        for side in SIDES:
            decks=[read(BASE/'openings'/l/'opening.json')['decks'][side] for l in labels]
            singles=Counter(k for deck in decks for k in deck)
            pairs=Counter(k for deck in decks for k in combinations(sorted(deck),2))
            out['decks'][group][side]={'distinct_unordered':len({tuple(sorted(d)) for d in decks}),
                'top_cards':singles.most_common(4),'top_pairs':pairs.most_common(2)}
    for side in SIDES:
        train_decks=[set(read(BASE/'openings'/l/'opening.json')['decks'][side]) for l in splits['train']]
        blind_decks=[set(read(BASE/'openings'/l/'opening.json')['decks'][side]) for l in blind]
        overlap=Counter(max(len(b&t) for t in train_decks) for b in blind_decks)
        out['decks']['blind'][side]['maximum_shared_cards_with_one_training_deck']=dict(overlap)
    groups={**splits,'blind':blind}
    for side in SIDES:
        model=read(OUT/('student-'+side+'.json')); out['branches'][side]={};out['policy'][side]={}
        other=next(s for s in SIDES if s!=side)
        for group,labels in groups.items():
            out['branches'][side][group]=branch_summary(labels,side,model)
            if group=='train':continue
            strategies=out['policy'][side][group]={}
            for mode in ('single','multi'):
                strategies[mode]={name:policy_summary(labels,side,mode,foes,catalog) for name,foes in (
                    ('r22',['r22']),('historical',[other]),('both_opponents',['r22',other]))}
    dump(OUT/'results.json',out)
    print('Analyzed',OUT,flush=True)


if __name__=='__main__':main()
