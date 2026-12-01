"""Materialize a two-seat research runner from the verified r5 production libraries."""
from pathlib import Path
import gzip
import sys
import re
import shutil
import subprocess
import json
import os

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'pvp79_overnight'))
from common import OUT as NIGHT, ROOT, PREV, PIN, TRANSFER, VERSION, RELEASE, read, save
from build_native import sha
from guard import usage, disk_reason

OUT=ROOT/'test_results/ai-matchups-pairs-20261201'
BUILD=OUT/'build'
WORK=OUT/'scratch'
BINARY=BUILD/'Release/event_match.exe'
MODELS=OUT/'models'
def guard_disk():
    used=usage(OUT)
    free=shutil.disk_usage(OUT).free
    reason=disk_reason(used,free)
    if reason:raise RuntimeError((reason,used,free))
    return used,free

def gzread(path):
    with gzip.open(path,'rt',encoding='utf8') as src:return json.load(src)

def gzsave(path,data):
    tmp=path.with_suffix('.part')
    with gzip.open(tmp,'wt',encoding='utf8',compresslevel=3) as dst:
        json.dump(data,dst,ensure_ascii=False,separators=(',',':'))
    os.replace(tmp,path)

def setup():
    for p in [BUILD,WORK,MODELS,OUT/'receipts']:p.mkdir(exist_ok=True)
    guard_disk()
    record=read(TRANSFER/'build.json')
    assert read(ROOT/'dist/latest-native-release.json')['version']==VERSION
    assert sha(RELEASE/'PvZPvPNative.exe')==record['exe_sha256']
    assert all(sha(PIN/'lib'/n)==h for n,h in record['libraries'].items())
    previous=NIGHT/'build'
    for n in ['ai_nn_build.h','night_cards.h']:shutil.copyfile(previous/n,BUILD/n)
    header=(previous/'night_monitor.h').read_text(encoding='utf8')
    key='if(!a[1].valid&&!a[3].valid)return;'
    assert header.count(key)==1
    header=header.replace(key,key+'\n        if(cfg.value("require_immediate",false) && !a[1].valid)return;')
    (BUILD/'night_monitor.h').write_text(header,encoding='utf8')
    text=(previous/'event_match.cpp').read_text(encoding='utf8')
    key='monitor.before(*session,config,student,send_option,prefix);'
    assert text.count(key)==1
    text=text.replace('J student=nullptr;', '''J opponent=nullptr;
    J opponent_config=config.value("opponent",J::object());
    if(opponent_config.contains("model")){std::ifstream f(opponent_config.at("model").get<std::string>());opponent=J::parse(f);}
    J student=nullptr;''').replace(key,'''if(opponent_config.value("side",std::string())==s.name)
                    monitor.before(*session,opponent_config,opponent,send_option,prefix);
                else monitor.before(*session,config,student,send_option,prefix);''')
    (BUILD/'event_match.cpp').write_text(text,encoding='utf8')
    cache=(PIN/'b/CMakeCache.txt').read_text(encoding='utf8')
    cm=re.search(r'^CMAKE_COMMAND:INTERNAL=(.+)$',cache,re.M)[1]
    subprocess.run([cm,'-S',PREV,'-B',BUILD,'-G','Visual Studio 17 2022','-A','x64',
                    '-DPIN_SOURCE='+(PIN/'s').as_posix(),'-DPIN_LIB='+(PIN/'lib').as_posix()],check=True)
    subprocess.run([cm,'--build',BUILD,'--config','Release','--parallel','3','--target','event_match'],check=True)
    for f in RELEASE.glob('SDL2*.dll'):shutil.copyfile(f,BINARY.parent/f.name)
    early=NIGHT/'acceptance/plant.json'
    assert sha(early)==read(NIGHT/'acceptance/freeze.json')['sha256']['plant']
    shutil.copyfile(early,MODELS/'plant-early.json')
    champions=read(NIGHT/'state.json')['champions']
    save(MODELS/'plant-final.json',champions['plant'])
    save(MODELS/'zombie-final.json',champions['zombie'])
    assert sha(MODELS/'plant-final.json')!=sha(early)
    from run_games import FROZEN
    src=FROZEN/'ranked-seven-20261120/battle/weights/macro.json'
    d=read(src);c=json.loads(subprocess.check_output([BINARY,'--contract'],cwd=RELEASE))
    assert c['fingerprint'] in (BUILD/'ai_nn_build.h').read_text()
    old=d['behaviors'];new=c['behaviors']
    assert d['enabled_heads'][2]
    for i,row in enumerate(d['unit']['weight']):
        assert len(row)==16+len(old)
        d['unit']['weight'][i]=row[:16]+[row[16+old.index(k)] if k in old else 0. for k in new]
    d.update(behaviors=new,sim_fingerprint=c['fingerprint'],rules_hash=c['rules_hash'],catalog_hash=c['catalog_hash'])
    save(MODELS/'macro.json',d)
    save(OUT/'build.json',dict(version=VERSION,runner=sha(BINARY),release=record['exe_sha256'],
         draft=record['draft_sha256'],contract=c,macro_source=str(src),macro_source_sha256=sha(src),
         frozen={p.stem:sha(p) for p in MODELS.glob('*.json') if p.stem!='paired'}))
if __name__=='__main__':setup()

