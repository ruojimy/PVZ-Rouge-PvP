"""Replay a frozen matchup and retain only its flag commands and log evidence."""
from matches import *
def main():
    games.initialize();games.WORK=WORK
    cohort=gzread(OUT/'cohorts.json.gz')['match'];checked={}
    for seed in [110100230,110100225]:
        sc=next(s for s in cohort if s['seed']==seed)
        receipt=gzread(OUT/'receipts'/('match-'+str(seed)+'.gz'))['result']['zombie-final']['r22']
        with games.corpus(sc) as p:
            guard_disk()
            cfg=p/'opts.json';log=p/'events.jsonl';inputs=p/'inputs.json';footer=p/'game.jsonl'
            save(cfg,config('plant',sc)|{'opponent':config('zombie',sc,'zombie-final')})
            subprocess.run([BINARY,'--corpus',p,'--id','000','--out',footer,'--no-records','--digest-every','0',
                '--limit-seconds','1200','--control-hz','15','--dump-inputs',inputs,'--log',log],
                cwd=RELEASE,env={**os.environ,'PVZ_BRANCH_CONFIG':str(cfg)},capture_output=True,check=True,timeout=600)
            f=json.loads(footer.read_bytes().splitlines()[-1]);assert f['log_sha256']==receipt['digest'] and not f['ai_error']
            all_cmd=[{'tick':int(t),**c} for t,cmds in read(inputs)['inputs'].items() for c in cmds if c['type'] in ['rally','rally_group']]
            groups=Counter(c['type']+':'+c.get('color','default') for c in all_cmd)
            events=[]
            with log.open(encoding='utf8') as stream:
                for line in stream:
                    e=json.loads(line)
                    if 'rally' in e.get('event',''):events.append(e)
            checked[str(seed)]=dict(digest=receipt['digest'],student=receipt['actions']['zombie'],commands=all_cmd,
                count=groups,logged_events=events[:20],total_logged_events=len(events),temporary_bytes=usage(p))
            if groups['rally:blue'] and groups['rally_group:blue']:break
    save(OUT/'flag-check.json',checked)
    print({k:v['count'] for k,v in checked.items()})
if __name__=='__main__':main()

