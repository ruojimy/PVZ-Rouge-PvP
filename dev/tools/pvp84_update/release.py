"""Offline only. Produce a signed index last, never upload it or change the installed game.

The offline root authorizes one RSA-3072 release public key for a bounded sequence range:
  python release.py authorize --root <private.pem> --public <release.pub> --first 1 --last 10 --expires <unix> --out delegation
  python release.py make --kind windows --old <old-dir> --new <new-dir> --key <private.pem> --delegation delegation --seq 1 --tag <release-tag> --version <label> --out <empty-dir>
For android use aligned, signed APKs, --build <installed BUILD>, --target <new BUILD>,
--code <new versionCode>. For content, --build is exact and --new a complete overlay
of almanac.json (NOTES/BRIEF maps) and/or the paired AI files. Empty overlay reverts to built-ins.
Set OPENSSL to an absolute executable if not on PATH. Keys never enter the artifact directory.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time
import zipfile
from patch import BLOCK, digest, encode, restore

OPENSSL = os.environ.get("OPENSSL", "openssl")
AI = {"seat-policy-v1.json", "ranked-fast-heads.json"}
PC_ROOT = {"PvZPvPNative.exe", "SDL2.dll", "SDL2_mixer.dll", "SDL2_ttf.dll",
           "SDL2_image.dll", "SHA256SUMS", "release-revision.json"}
PC_TREES = {"extract", "图片", "音效", "音乐", "fonts"}


def raw(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def openssl(*args, data=None):
    return subprocess.run([OPENSSL, *map(str, args)], input=data, stdout=subprocess.PIPE, check=True).stdout


def modulus(key, public=False):
    pem = key.read_bytes() if public else openssl("pkey", "-in", key, "-pubout")
    keyinfo = openssl("rsa", "-pubin", "-noout", "-text", "-modulus", data=pem)
    n = keyinfo.split(b"Modulus=")[-1].strip().decode().lower()
    if not re.fullmatch("[89a-f][0-9a-f]{767}", n) or b"Exponent: 65537 " not in keyinfo:
        raise ValueError("expected RSA-3072 e=65537")
    return n


def sign(key, payload):
    sig = openssl("dgst", "-sha256", "-sign", key, data=payload)
    if len(sig) != 384:
        raise ValueError("wrong signature size")
    return sig.hex().encode()


def authorize(a):
    root = modulus(a.root)
    key = modulus(a.public, True)
    if root == key or not 0 < a.first <= a.last or not time.time() < a.expires:
        raise ValueError("invalid delegation")
    cert = raw(dict(role="pvp84-release", channel=a.channel, key=key,
                    first=a.first, last=a.last, expires=a.expires))
    with a.out.open("xb") as f:
        f.write(sign(a.root, cert)+b"\n"+cert+b"\n")
    print("Compile this public modulus into trust.h before distribution:", root)


def pc_files(root):
    files = {}
    for name in sorted(PC_ROOT | PC_TREES):
        node = root/name
        if node.is_symlink():
            raise ValueError(node)
        if not node.exists():
            continue
        for p in sorted(node.rglob("*")) if name in PC_TREES else [node]:
            if p.is_symlink():
                raise ValueError(p)
            if p.is_file():
                rel = p.relative_to(root).as_posix()
                if name in PC_TREES and p.suffix.lower() in {".exe", ".cmd", ".dll", ".bat", ".ps1", ".so", ".dex", ".py"}:
                    raise ValueError(rel)
                files[rel] = p
    if not {"PvZPvPNative.exe", "extract/data/__init__.json"} <= files.keys():
        raise ValueError("not an installed game directory")
    return files


def artifact(folder, data):
    hashes = []
    for pos in range(0, len(data), BLOCK):
        part = data[pos:pos+BLOCK]
        sha = digest(part)
        dest = folder/(sha+".p84")
        if not dest.exists():
            with dest.open("xb") as f:
                f.write(part)
        if digest(dest.read_bytes()) != sha:
            raise ValueError("bad cached chunk")
        hashes.append(sha)
    return dict(size=len(data), sha=digest(data), chunks=hashes)


def file_recipe(folder, path, old, new, apk=False):
    item = dict(path=path, base=digest(old) if old is not None else "")
    if new is None:
        return dict(item, remove=True)
    full = encode(b"", new)
    if restore(b"", full, len(new)) != new:
        raise ValueError("full round trip failed")
    item.update(size=len(new), sha=digest(new), full=artifact(folder, full))
    if old and len(new) >= 4096:
        patch = encode(old, new, apk)
        if len(patch)*5 < len(full)*4:
            if restore(old, patch, len(new)) != new:
                raise ValueError("delta round trip failed")
            item["delta"] = artifact(folder, patch)
    return item


def token(s):
    if not s or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,94}", s):
        raise ValueError("unsafe version, build or tag")
    return s


def make(a):
    delegation = a.delegation.read_bytes()
    sig, cert, end = delegation.split(b"\n")
    auth = json.loads(cert)
    now = int(time.time())
    expires = now + a.days*86400
    if (end or len(sig) != 768 or auth["channel"] != a.channel or auth["key"] != modulus(a.key)
            or not auth["first"] <= a.seq <= auth["last"] or not now < expires <= auth["expires"]):
        raise ValueError("invalid delegation or validity window")
    result = []
    if a.out.exists() and any(a.out.iterdir()):
        raise ValueError("use an empty output directory")
    a.out.mkdir(parents=True, exist_ok=True)
    if a.kind == "windows":
        before, after = pc_files(a.old), pc_files(a.new)
        if (a.old/"PvPUpdate.exe").read_bytes() != (a.new/"PvPUpdate.exe").read_bytes():
            raise ValueError("helper upgrade requires a full installation")
        a.build, a.target = [json.loads(s["extract/data/__init__.json"].read_bytes())["BUILD"] for s in (before, after)]
        for path in sorted(before.keys() | after.keys()):
            old = before[path].read_bytes() if path in before else None
            new = after[path].read_bytes() if path in after else None
            if old != new:
                result.append(file_recipe(a.out, path, old, new))
        if not any(f["path"] == "PvZPvPNative.exe" for f in result):
            raise ValueError("program upgrade requires a changed EXE")
    elif a.kind == "android":
        if not a.code or a.code <= 0:
            raise ValueError("versionCode required")
        certs = []
        for apk, expected in ((a.old,a.build),(a.new,a.target)):
            info = subprocess.check_output([a.apksigner, "verify", "--print-certs", str(apk)])
            certs.append(sorted(re.findall(rb"Signer #\d+ certificate SHA-256 digest: ([a-fA-F0-9]{64})",info)))
            with zipfile.ZipFile(apk) as z:
                if (json.loads(z.read("assets/extract/data/__init__.json"))["BUILD"] != expected
                        or "lib/arm64-v8a/libmain.so" not in z.namelist()):
                    raise ValueError("APK build or ABI does not match the update index")
        if not certs[0] or certs[0] != certs[1]:
            raise ValueError("APK signer changed")
        result.append(file_recipe(a.out, "base.apk", a.old.read_bytes(), a.new.read_bytes(), True))
    else:
        a.target = a.build
        paths = {x.name for x in a.new.iterdir()}
        if paths - (AI | {"almanac.json"}) or (AI & paths and not AI <= paths):
            raise ValueError("unknown overlay or incomplete AI pair")
        for name in sorted(paths):
            content = (a.new/name).read_bytes()
            if not isinstance(json.loads(content), dict):
                raise ValueError(name)
            result.append(file_recipe(a.out, name, None, content))
    if a.kind != "content" and a.target == a.build:
        raise ValueError("native changes require a new simulation build")
    platforms = {"windows":"x64", "android":"arm64-v8a"} if a.kind == "content" else {a.kind: "x64" if a.kind=="windows" else "arm64-v8a"}
    for platform, abi in platforms.items():
        index = raw(dict(schema=1, platform=platform, abi=abi, channel=a.channel, seq=a.seq,
                         issued=now, expires=expires, version=token(a.version), tag=token(a.tag),
                         build=token(a.build), target=token(a.target), code=a.code, kind=a.kind,
                         notes=a.notes, files=result))
        signed = delegation + sign(a.key, index) + b"\n" + index
        if len(signed)>2*BLOCK or len(a.notes.encode()) > 512:
            raise ValueError("index or notes too large")
        with (a.out/f"pvp84-{a.channel}-{platform}-{abi}-{a.build}.idx").open("xb") as f:
            f.write(signed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    for func, paths, ints in [(authorize, ("root","public","out"), ("first","last","expires")),
                              (make, ("key","delegation","out","new"), ("seq",))]:
        p = commands.add_parser(func.__name__)
        p.set_defaults(run=func)
        p.add_argument("--channel", choices=("stable","preview"), default="preview")
        for opt in paths:
            p.add_argument("--"+opt, type=Path, required=True)
        for opt in ints:
            p.add_argument("--"+opt, type=int, required=True)
    p.add_argument("--kind", choices=("windows","android","content"), required=True)
    p.add_argument("--old", type=Path)
    p.add_argument("--tag", required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--build")
    p.add_argument("--target")
    p.add_argument("--notes", default="")
    p.add_argument("--days", type=int, default=14)
    p.add_argument("--code", type=int, default=0)
    p.add_argument("--apksigner", default="apksigner")
    args = parser.parse_args()
    args.run(args)
