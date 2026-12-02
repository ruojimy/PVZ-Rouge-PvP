"""Check default native draft lookup on the complete frozen package and audit the receipts."""
import experiment as e
from experiment import OUT, BIN, REC, MODELS, ROOT, RELEASE, SIDES, read, sha, get, save
import os
import json
import subprocess

def full_package_draft(sc,package):
    env=dict(os.environ,PVZ_AI_POLICY=str(package),PVZ_TEST_ROOT=str(RELEASE),PVP_USERDATA=str(OUT/'scratch'/'isolated-user'))
    env.pop('PVZ_RANKED_FAST_HEADS',None)
    with e.games.native_popen([BIN/'ranked_draft_room.exe'],cwd=RELEASE,env=env,stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW) as room:
        def ask(**data):
            room.stdin.write(json.dumps(data,ensure_ascii=False).encode()+b'\n');room.stdin.flush()
            line=room.stdout.readline()
            if not line:raise RuntimeError(room.stderr.read().decode('utf8','replace'))
            out=json.loads(line);assert 'error' not in out,out
            return out
        try:
            st=ask(op='start',seed=sc['seed'],map=sc['map'],night=sc['night'],weather=sc['weather'])
            assert st['terrain']['terrain_hash']==sc['terrain_hash']
            for step in sc['sampling']:
                assert ask(op='selected')['card']==step['first']
                assert st['action']['side']==step['side']
                st=ask(op='act',key=step['card'])
            assert st['action'] is None and st['history']==sc['draft_history'] and st['decks']==sc['decks'] and st['rules']==sc['rules']
        finally:room.stdin.close()

def main():
    res=read(OUT/'results.json');f=read(OUT/'freeze.json');cand=MODELS/'seat-policy-v1.json'
    assert sha(cand)==res['package_sha256']==f['package']
    parts=read(cand)
    for k,item in f['parts'].items():
        assert sha(item['path'])==parts['origin_sha256'][k] and read(item['path'])==parts[k]
    data=subprocess.check_output([BIN/'ranked_draft_room.exe'],input=b'{"op":"catalog"}\n',cwd=RELEASE)
    cards=json.loads(data.splitlines()[-1])['cards']
    assert set(cards)==set(parts['draft']['keys'])
    smoke=[get(REC/f'package-{i}.gz') for i in range(2)]
    for receipt in smoke:
        assert receipt['reference']==receipt['results']['digest']
        full_package_draft(receipt['opening'],cand)
    current=read(ROOT/'dist/latest-native-release.json')
    assert sha(current['target'])==current['exe_sha256']==read(OUT/'build.json')['exe']
    assert sha(e.SHIPPED)==read(OUT/'plan.json')['policy_sha256']
    assert not list((OUT/'scratch').iterdir())
    save(OUT/'verification.json',dict(version=e.VERSION,package_sha256=sha(cand),native_vocab=len(cards),
        native_default_draft_actions=sum(len(r['opening']['sampling']) for r in smoke),
        combined_reference_log_matches=len(smoke),formal_exe_sha256=current['exe_sha256'],
        shipped_policy_sha256=sha(e.SHIPPED),scratch_empty=True))

if __name__=='__main__':main()
