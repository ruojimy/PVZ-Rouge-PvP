"""Use a VS x64 developer prompt and OPENSSL. All test keys and outputs are temporary."""
import argparse
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from zipfile import ZipFile
import zlib
from patch import TRIPLE, encode, restore
from release import authorize, make, modulus, openssl, sign, raw, artifact

ROOT = Path(__file__).resolve().parents[2]


def reference_tests():
    def apk(data):
        stream = io.BytesIO()
        with ZipFile(stream, "w") as z:
            z.writestr("assets/shared", bytes(range(256))*400)
            z.writestr("lib/arm64-v8a/libmain.so", data)
        return stream.getvalue()+b"end bytes"
    old, new = apk(b"before"), apk(b"after")
    for base, target, is_apk in [(old,new,True),(b"",new,False),(old,new,False)]:
        patch = encode(base,target,is_apk)
        assert restore(base,patch,len(target)) == target
        for invalid in [patch[:-1], patch+b"x", zlib.compress(TRIPLE.pack(0,len(old),1))]:
            try:
                restore(base,invalid,len(target))
            except (ValueError,zlib.error):
                continue
            raise AssertionError("invalid patch accepted")


def fixtures(tmp):
    (tmp/"isolated-test.flag").touch()
    keys = [tmp/(n+".pem") for n in ("testroot","release")]
    for key in keys:
        key.write_bytes(openssl("genpkey","-algorithm","RSA","-pkeyopt","rsa_keygen_bits:3072"))
    public = tmp/"release.pub"
    public.write_bytes(openssl("pkey","-in",keys[1],"-pubout"))
    auth = tmp/"delegation"
    authorize(argparse.Namespace(root=keys[0],public=public,channel="preview",first=1,last=10,
                                 expires=int(time.time())+86400*30,out=auth))
    (tmp/"update").mkdir()
    trust = (ROOT/"src/update/trust.h").read_text("utf8")
    (tmp/"update/trust.h").write_text(trust.replace('root_modulus[] = ""',
        'root_modulus[] = "'+modulus(keys[0])+'"'),encoding="utf8")
    old=tmp/"installed"
    new=tmp/"target"
    shared=os.urandom(2**20)
    for folder, build in ((old,"test1"),(new,"test2")):
        (folder/"extract/data").mkdir(parents=True)
        (folder/"extract/data/__init__.json").write_bytes(raw({"BUILD":build}))
        (folder/"PvZPvPNative.exe").write_bytes(shared+build.encode())
        (folder/"PvPUpdate.exe").write_bytes(b"fixture")
    args=argparse.Namespace(kind="windows",channel="preview",seq=1,days=2,delegation=auth,
        key=keys[1],tag="local",version="test2",code=0,notes="test",out=tmp/"artifacts",new=new,old=old)
    make(args)
    good=next(args.out.glob("*.idx")).read_bytes()
    (tmp/"good.idx").write_bytes(good)
    obj=json.loads(good.split(b"\n",3)[3])
    def altered(name, payload, signing_key=keys[1]):
        (tmp/(name+".idx")).write_bytes(auth.read_bytes()+sign(signing_key,payload)+b"\n"+payload)
    altered("expired",raw(dict(obj,issued=10,expires=11)))
    altered("wrong-key",raw(obj),keys[0])
    altered("duplicate",b'{"seq":4,'+raw(obj)[1:])
    altered("unsafe",raw(obj).replace(b'PvZPvPNative.exe',b'../PvZPvPNative.exe'))
    altered("platform",raw(dict(obj,abi="arm64-v8a")))
    (tmp/"tamper.idx").write_bytes(good[:-1]+b"x")
    obj["files"][0]["delta"]=artifact(args.out,zlib.compress(TRIPLE.pack(0,0xffffffff,1)))
    altered("bounds",raw(obj))
    overlay=tmp/"overlay"
    overlay.mkdir()
    for seq in (2,3):
        (overlay/"almanac.json").write_bytes(raw({"NOTES":{"zombie:普通僵尸":str(seq)}}))
        args.kind="content";args.new=overlay;args.seq=seq;args.version="content"+str(seq)
        args.out=tmp/args.version
        make(args)
        index=next(args.out.glob("*windows*.idx"))
        (tmp/("overlay.idx" if seq==2 else "next.idx")).write_bytes(index.read_bytes())
    cache=tmp/"cache";cache.mkdir()
    for part in tmp.glob("*/*.p84"):
        (cache/(part.stem+".part")).write_bytes(part.read_bytes())


def test_native():
    with tempfile.TemporaryDirectory(prefix="pvp84-test-") as folder:
        tmp=Path(folder)
        fixtures(tmp)
        subprocess.run(["cl","/nologo","/EHsc","/utf-8","/std:c++20","/MT","/DNOMINMAX",
            "/DWIN32_LEAN_AND_MEAN","/I"+folder,"/I"+str(ROOT/"src"),"/I"+str(ROOT/"third_party"),
            str(ROOT/"tools/pvp84_update/offline_test.cpp"),str(ROOT/"src/update/core.cpp"),
            str(ROOT/"src/update/platform_win.cpp"),"/Fe:check.exe","/link",
            str(ROOT/"build/app-typed72-v2/Release/pvzsnapshot_zlib.lib"),
            "bcrypt.lib","winhttp.lib","shell32.lib"],cwd=tmp,check=True)
        subprocess.run([str(tmp/"check.exe")],cwd=tmp,check=True)


if __name__=="__main__":
    reference_tests()
    test_native()
