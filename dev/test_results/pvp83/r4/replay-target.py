import sys,os,subprocess,json,hashlib
from pathlib import Path
sys.path.insert(0,'tools')
import run_cpp_suite as r
out=Path("test_results/pvp83/r4/replay-transfer").resolve()
out.mkdir(exist_ok=True)
scratch=r.make_scratch_dir(out,None)
fixture=scratch/"fixture-root"
(out/"scratch-paths.json").write_text(json.dumps(dict(scratch=str(scratch))),encoding="utf8")
r.build_fixture(out,r.REFERENCE,fixture)
fingerprints=r.bytecode_ref_fingerprints(out,r.REFERENCE,fixture)
exe=Path("build/app-typed72-v2/Release/cpp_tests.exe").resolve()
for mod in ["test_pvp_replay_transfer","test_pvp_spectators49"]:
 t=scratch/"tmp"/mod;t.mkdir(parents=True)
 env=dict(os.environ,PVZ_TEST_ROOT=str(fixture),TEMP=str(t),TMP=str(t),TMPDIR=str(t),PVZ_REAL_THREADS="1",SDL_VIDEODRIVER="dummy",SDL_AUDIODRIVER="dummy",APPDATA=str(scratch/"userdata"/mod),PVP_USERDATA=str(scratch/"userdata"/mod/"pvp_userdata"),PVZ_TEST_PYTHON=sys.executable,PVZ_RELAY_FIXTURE=str(r.ROOT/"tools/relay_fixture_server.py"),PVZ_BYTECODE_REF_DIR=str(r.ROOT/"references/bytecode"),PVZ_BYTECODE_REF_FINGERPRINTS=str(fingerprints))
 with (out/(mod+'.log')).open('wb') as log:
  rc=subprocess.run([str(exe),'-m',mod,'--json',str(out/(mod+'.json'))],env=env,stdout=log,stderr=subprocess.STDOUT,timeout=420).returncode
 print(mod,rc,flush=True)
