"""Cross-check both sampling rules, the released assets and physical command effects."""
from collections import Counter
from pathlib import Path
import json
from build_native import ROOT, OUT, BUILD, SOURCE, sha, dump
from run_games import SPAWN_VETO
from pin_release import MANIFEST, PIN_SOURCE


def read(p):
    return json.loads(Path(p).read_text(encoding='utf8'))


def main():
    manifest=read(OUT/'build.json')
    release=read(MANIFEST)
    assert manifest['release']==sha(Path(release['release'])/'PvZPvPNative.exe')
    draft=Path(manifest['data_root'])/'extract/data/pvp/ai/ranked-fast-heads.json'
    assert manifest['draft_bundle']==sha(draft)
    for p,h in manifest['production_files'].items():assert sha(PIN_SOURCE/p)==h
    compiled=BUILD/'Release'
    for name in ('event_match','reference_match','ranked_draft_room','native_cold_export'):
        assert manifest['binaries'][name]==sha(compiled/(name+'.exe'))
    splits=read(OUT/'splits.json')
    labels=splits['train']+splits['blind-a']+splits['blind-b']+splits['greedy']
    assert len(set(labels))==73
    decks={s:set() for s in ('plant','zombie')}
    maps=set();seeds=set();cold_hashes={}
    for label in labels:
        corpus=OUT/'openings'/label
        o=read(corpus/'opening.json')
        index=read(corpus/'index.json');entry=index['entries'][0]
        if index['atlas']=='../../atlas.bin':
            assert index['native_atlas_sha256']==read(OUT/'prepared.json')['atlas_sha256']
        else:assert sha(corpus/index['atlas'])==index['native_atlas_sha256']
        assert sha(corpus/'cold.json')==entry['cold_sha256'] and sha(corpus/'draw.json')==entry['draw_sha256']
        cold=read(corpus/'cold.json')
        assert cold['constants']['homing_height'] and 'map_environment' in cold['battle'] and 'ai_zombie_points' in cold['battle']
        assert cold['battle']['rules']==o['rules'] and cold['battle']['mode']=='duel' and cold['battle']['bans']==o['bans']
        rules=o['rules']
        assert rules['ranked'] and not rules['extra_slot'] and rules['plant_slots']==rules['zombie_slots']==7
        assert len(o['sampling'])==len(o['draft_history'])==30
        assert o['map']=='家院' and o['weather']=='clear' and not o['night']
        assert o['seed'] not in seeds;seeds.add(o['seed']);maps.add(o['terrain_hash']);cold_hashes[label]=entry['cold_sha256']
        for s,deck in o['decks'].items():
            sig=tuple(sorted(deck));assert len(set(deck))==7 and cold['players'][s]['deck']==deck
            if label not in splits['greedy']:
                assert sig not in decks[s];decks[s].add(sig)
    gametotals={};combined={}
    for variant,path in [('event',OUT),('simultaneous',OUT/'four-way')]:
        totals=Counter(); report=read(path/'results.json');config=read(path/'freeze.json')
        assert config['native_binary_sha256']==sha(compiled/'event_match.exe')
        assert len(read(path/'preflight/equivalence.json'))==3
        assert len(read(path/'preflight/commands.json'))==4
        assert set(config['development_openings'])==set(splits['train'])
        for file in (path/'games').glob('*/*.json'):
            result=read(file);totals['games']+=1;totals[result['mode']]+=1
            for side,st in result['study'].items():
                if result['mode'] in ('single','multi') and result['side']==side:
                    assert result['student_sha256']==config[side]['sha256']
                if result['mode']=='trace': assert st['interventions']==0
                for a in st['activity']:
                    if a['error']:
                        assert a['error'] in SPAWN_VETO
                        totals['gameplay_spawn_vetoes']+=1;continue
                    c=a['command']
                    if c['type']!='deploy':continue
                    assert type(c['facing']) is int and c['facing'] in (-1,1)
                    totals['accepted_experimental_deploys']+=1
                    t=round(30*a['t'])
                    # Log may be captured after the native step processing this command.
                    found=any(x['side']==side and x['card']==c['card'] and abs(x['tick']-t)<=1 for x in result['deployments'])
                    if found:totals['matched_native_deploy_records']+=1
                for e in st['events']:
                    if e.get('spawned'):
                        assert e.get('built') and e.get('grave_id')
                        totals['successful_forward_chains']+=1
        assert totals['accepted_experimental_deploys']==totals['matched_native_deploy_records']
        gametotals[variant]=dict(totals)
        combined[variant]={s:{'training_labels':report['branches'][s]['train']['changed_utility'],
            'blind_hindsight':report['branches'][s]['blind']['hindsight_extra_winnable_openings'],
            'blind_online':{m:{f:report['policy'][s]['blind'][m][f]['normal_win_delta_count']
                              for f in ('r22','historical','both_opponents')} for m in ('single','multi')}} for s in decks}
    equivalent=0; nonidentical=Counter();vetoed_openings={}
    for label in labels:
        foes=['r22'] if label in splits['train'] else ['r22','plant','zombie']
        for foe in foes:
            receipt=Path('games')/label/(foe+'-trace.json')
            a=read(OUT/receipt);b=read(OUT/'four-way'/receipt)
            assert [a[k] for k in ('digest','regular','extended','seconds')]==[b[k] for k in ('digest','regular','extended','seconds')]
            equivalent+=1
            if foe=='r22':
                both={**a['study']['zombie']['vetoed_templates'],**b['study']['zombie']['vetoed_templates']}
                if both:vetoed_openings[label]=both
            if foe!='r22' and label not in splits['greedy']:
                baseline=read(OUT/'games'/label/'r22-trace.json')
                nonidentical[foe]+=baseline['digest']!=a['digest']
    legacy=ROOT/'test_results/ai-nn-pvp79-r4-branches-20261130-verified'
    cold_changes=Counter()
    for label in splits['train']:
        a=legacy/'games'/label/'r22-trace.json'
        if not a.exists():continue
        a=read(a); b=read(OUT/'games'/label/'r22-trace.json')
        assert a['seed']==b['seed'];cold_changes['same_opening_compared']+=1
        cold_changes['different_log']+=a['digest']!=b['digest']
        cold_changes['different_regular_result']+=a['regular']!=b['regular']
        cold_changes['different_extended_result']+=a['extended']!=b['extended']
    evidence={'version':manifest['version'],'release_exe_sha256':manifest['release'],'draft_sha256':sha(draft),
            'old_cold_vs_production_control_only':dict(cold_changes),
            'original_shipping_static_library_games_verified':len(read(OUT/'preflight/shipping-equivalence.json')) if (OUT/'preflight/shipping-equivalence.json').exists() else 0,
            'checkpoint_sha256':read(draft)['checkpoint_sha256'],'native_sources_checked':len(manifest['production_files']),
            'native_deathmatch_seconds':rules['deathmatch_seconds'],'reporting_cutoff_seconds':600,
            'extension_limit_seconds':1200,'sampling_rule_baseline_digest_agreements':equivalent,
            'historical_opponent_log_differs_from_r22_blind':dict(nonidentical),'independent_terrain_hashes':len(maps),
            'native_template_veto_by_opening':vetoed_openings,
            'unique_decks_by_side_excluding_greedy':{k:len(v) for k,v in decks.items()},'cold_sha256':cold_hashes,
            'receipt_counts':gametotals,'summary':combined,
            'research_source_sha256':{p.name:sha(p) for p in SOURCE.iterdir() if p.suffix in ('.py','.h','.txt','.cpp')},
            'headless_source_sha256':sha(ROOT/'build/ai-nn/src/headless_match.cpp'),
            'result_sha256':{v:sha(p/'results.json') for v,p in [('event',OUT),('simultaneous',OUT/'four-way')]}}
    dump(OUT/'audit.json',evidence)
    print(json.dumps({k:evidence[k] for k in ('receipt_counts','summary')},indent=2))


if __name__=='__main__':main()
