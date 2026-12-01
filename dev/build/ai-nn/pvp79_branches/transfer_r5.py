"""Transfer the four frozen r4 battle heads on the same native draft seeds in r5."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import json
import re
import shutil
import subprocess
import sys
import zipfile
from build_native import ROOT, SOURCE, OUT as MAIN, sha, dump
import prepare
import run_games
import summarize

VERSION='1.6.0.79-typed.20261130-r5'
DEST=MAIN/'transfer-r5'
PIN=ROOT/'build/ai79-r5-transfer'
BUILD=PIN/'b'
read=run_games.read


def setup():
    from instrument import generate
    DEST.mkdir(exist_ok=True)
    release=read(ROOT/'dist/PvP79-r5-发行清单.json')
    assert release['version']==VERSION
    official=Path(release['release']); package=Path(release['developer_package'])
    working=ROOT/'build/app-typed72-v2/Release'
    assert sha(official/'PvZPvPNative.exe')==sha(working/'PvZPvPNative.exe')==release['exe_sha256']
    assert sha(package)==release['developer_sha256']
    source=PIN/'s';lib=PIN/'lib';lib.mkdir(exist_ok=True,parents=True)
    checked=0
    with zipfile.ZipFile(package) as archive:
        for info in archive.infolist():
            rel=info.filename.partition('/')[2]
            if info.is_dir() or not rel.startswith(('src/','third_party/','build/typed72-integrated-v44/source/src/')):continue
            dest=(source/rel).resolve();assert dest.is_relative_to(source.resolve())
            data=archive.read(info)
            if rel.startswith(('src/','build/typed72-integrated-v44/source/src/')) and not rel.startswith('src/uitools/') and rel.endswith(('.cpp','.inc','.h')):
                assert hashlib.sha256(data).hexdigest()==sha(ROOT/rel),rel;checked+=1
            dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
    hashes={}
    for n in ('pvzui','pvzcore','pvztyped72app','pvztyped72kernel','pvzsnapshot_zlib'):
        f=working/(n+'.lib');h=sha(f);shutil.copyfile(f,lib/f.name);assert h==sha(lib/f.name)==sha(f);hashes[f.name]=h
    assert sha(official/'PvZPvPNative.exe')==sha(working/'PvZPvPNative.exe')
    heads=official/'extract/data/pvp/ai/ranked-fast-heads.json'
    manifest={'version':VERSION,'data_root':str(official),'exe_sha256':release['exe_sha256'],
              'developer_sha256':release['developer_sha256'],'libraries':hashes,'verified_production_sources':checked,
              'draft_sha256':sha(heads),'draft_checkpoints':read(heads)['checkpoint_sha256']}
    BUILD.mkdir(parents=True,exist_ok=True)
    fp=hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest()
    (BUILD/'ai_nn_build.h').write_text(f'#pragma once\n#define AI_NN_SIM_FINGERPRINT "{fp}"\n',encoding='utf8')
    cpp=generate((SOURCE.parent/'src/headless_match.cpp').read_text(encoding='utf8'))
    assert cpp.count('1.6.0.79-typed.20261130-r4')==1
    (BUILD/'event_match.cpp').write_text(cpp.replace('1.6.0.79-typed.20261130-r4',VERSION),encoding='utf8')
    cache=(ROOT/'build/app-typed72-v2/CMakeCache.txt').read_text(encoding='utf8')
    cm=re.search(r'^CMAKE_COMMAND:INTERNAL=(.+)$',cache,re.M)[1]
    subprocess.run([cm,'-S',SOURCE,'-B',BUILD,'-G','Visual Studio 17 2022','-A','x64',
                    '-DPIN_SOURCE='+source.as_posix(),'-DPIN_LIB='+lib.as_posix()],check=True)
    subprocess.run([cm,'--build',BUILD,'--config','Release','--parallel','6','--target',
                    'event_match','reference_match','ranked_draft_room','native_cold_export'],check=True)
    for f in official.glob('SDL2*.dll'):shutil.copyfile(f,BUILD/'Release'/f.name)
    manifest['binaries']={f.stem:sha(f) for f in (BUILD/'Release').glob('*.exe')}
    dump(DEST/'build.json',manifest)
    splits=read(MAIN/'splits.json');labels=splits['blind-a']+splits['blind-b']
    dump(DEST/'plan.json',{'seeds':'all 24 previously held-out r4 seeds in the same batches; redrafted in the r5 native game',
         'single_map':'sunny day 家院, ranked 7 versus 7; native roll-out 600 seconds with continuation to 1200',
         'training':'none; import both r4 event and simultaneous heads without changing weights or margins',
         'opponent':'r5 built-in r22 only, each seat independently, one versus up to eight decision opportunities',
         'invalid_redraft':'record any seed failing the r5 rules; no substitution','labels':labels})
    prepare.VERSION=VERSION;prepare.BUILD=BUILD
    loaded=prepare.load_heads(heads)
    def materialize(label):
        folder=DEST/'openings'/label;folder.mkdir(parents=True,exist_ok=True)
        prior=read(MAIN/'openings'/label/'opening.json')
        sc=prepare.draft(prior['seed'],official,loaded)
        if sc is None:return None
        dump(folder/'opening.json',sc)
        return label
    with ThreadPoolExecutor(6) as pool:valid=[l for l in pool.map(materialize,labels) if l]
    assert valid
    dump(DEST/'splits.json',{k:[l for l in splits[k] if l in valid] for k in ('blind-a','blind-b')})
    atlas=DEST/'atlas.bin';first=DEST/'openings'/valid[0];exporter=BUILD/'Release/native_cold_export.exe'
    subprocess.run([exporter,first/'opening.json',first/'cold.json',atlas],cwd=official,capture_output=True,check=True,timeout=180)
    atlas_hash=sha(atlas)
    def cold(label):
        folder=DEST/'openings'/label; sc=read(folder/'opening.json');path=folder/'cold.json';draw=folder/'draw.json'
        proc=subprocess.run([exporter,folder/'opening.json',path,'--draw-only',draw],cwd=official,capture_output=True,check=True,timeout=180)
        assert json.loads(proc.stdout.splitlines()[-1])['atlas_sha256']==atlas_hash
        game=read(path)
        assert game['battle']['mode']=='duel' and game['battle']['rules']==sc['rules'] and game['battle']['bans']==sc['bans']
        assert all(game['players'][s]['deck']==sc['decks'][s] for s in ('plant','zombie')) and game['battle']['map_environment']
        item={**sc,'id':'000','cold':path.name,'draw':draw.name,'cold_sha256':sha(path),'draw_sha256':sha(draw)}
        dump(folder/'index.json',{'entries':[item],'atlas':'../../atlas.bin','native_atlas_sha256':atlas_hash})
    with ThreadPoolExecutor(6) as pool:list(pool.map(cold,valid))
    raw=subprocess.check_output([BUILD/'Release/ranked_draft_room.exe'],input=b'{"op":"catalog"}\n',cwd=official,timeout=60)
    cards=json.loads(raw.splitlines()[-1])['cards']
    dump(DEST/'cards.json',{k:{'behavior':v.get('behavior'),'producer':bool(v.get('producer'))} for k,v in cards.items()})


def bind(variant):
    src=MAIN if variant=='event' else MAIN/'four-way'
    out=DEST/variant;out.mkdir(exist_ok=True)
    run_games.OUT=out;run_games.BASE=DEST;run_games.CONTESTED=variant!='event'
    run_games.BINARY=BUILD/'Release/event_match.exe';summarize.OUT=out
    original=read(src/'freeze.json')
    for side in ('plant','zombie'):
        p=src/f'student-{side}.json';q=out/p.name
        assert sha(p)==original[side]['sha256']
        if not q.exists():shutil.copyfile(p,q)
        assert sha(p)==sha(q)
    return out


def play(variant):
    out=bind(variant);splits=read(DEST/'splits.json');labels=splits['blind-a']+splits['blind-b']
    jobs=[(l,'r22','both','trace') for l in labels]+[(l,'r22',s,m) for l in labels for s in ('plant','zombie') for m in ('single','multi')]
    run_games.run_jobs(jobs,'r5-'+variant,9)
    if variant=='event':
        for l in labels[:3]:
            f=out/(l+'-reference.jsonl')
            subprocess.run([BUILD/'Release/reference_match.exe','--corpus',DEST/'openings'/l,'--id','000','--out',f,'--no-records',
                            '--digest-every','0','--limit-seconds','1200','--control-hz','15'],cwd=read(DEST/'build.json')['data_root'],check=True,capture_output=True,timeout=750)
            line=json.loads(f.read_text(encoding='utf8').splitlines()[-1]);assert not line['ai_error'] and line['log_sha256']==read(out/'games'/l/'r22-trace.json')['digest']
    dump(out/'complete.json',{'game_receipts':len(jobs),'neutral_reference_matches':3 if variant=='event' else 0})


def report():
    splits=read(DEST/'splits.json');all_labels=splits['blind-a']+splits['blind-b']
    cards=read(DEST/'cards.json');report={'version':VERSION,'num_seeds':len(all_labels),'batch_size':{k:len(v) for k,v in splits.items()},'heads':{}}
    decks={s:[] for s in ('plant','zombie')};same_deck={s:0 for s in decks};same_regular=0;accepted=0;vetoes=0
    for l in all_labels:
        a=read(DEST/'openings'/l/'opening.json');b=read(MAIN/'openings'/l/'opening.json')
        assert a['seed']==b['seed']
        for s in decks:
            sig=tuple(sorted(a['decks'][s]));decks[s].append(sig);same_deck[s]+=sig==tuple(sorted(b['decks'][s]))
        a=read(DEST/'event/games'/l/'r22-trace.json');b=read(DEST/'four-way/games'/l/'r22-trace.json');assert a['digest']==b['digest']
        same_regular+=a['regular']==read(MAIN/'games'/l/'r22-trace.json')['regular']
    for variant in ('event','four-way'):
        folder=bind(variant);report['heads'][variant]={}
        assert read(folder/'complete.json')['game_receipts']==len(all_labels)*5
        for p in (folder/'games').glob('*/*.json'):
            g=read(p)
            for side,st in g['study'].items():
                for act in st['activity']:
                    if act['error']:
                        assert act['error'] in run_games.SPAWN_VETO;vetoes+=1;continue
                    c=act['command'];t=round(30*act['t'])
                    assert any(x['card']==c['card'] and x['side']==side and abs(x['tick']-t)<=1 for x in g['deployments'])
                    accepted+=1
        for s in decks:
            report['heads'][variant][s]={group:{m:summarize.policy_summary(labels,s,m,['r22'],cards) for m in ('single','multi')}
                for group,labels in {**splits,'both':all_labels}.items()}
    report.update(ordered_r4_seed_match=True,identical_r4_decks=same_deck,unique_r5_decks={s:len(set(v)) for s,v in decks.items()},
                  same_r4_regular_baseline=same_regular,matched_native_deploy_records=accepted,physical_spawn_rejections=vetoes,
                  equal_neutral_digests_between_variants=len(all_labels),games=len(all_labels)*10)
    dump(DEST/'results.json',report)
    print({v:{s:[report['heads'][v][s]['both'][m]['normal_win_delta_count'] for m in ('single','multi')] for s in decks} for v in report['heads']})

if __name__=='__main__':
    if sys.argv[1]=='setup':setup()
    elif sys.argv[1]=='report':report()
    else:play(sys.argv[1])
