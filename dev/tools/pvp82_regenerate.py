"""PvP82: merge owned Python source edits onto the reviewed generated C++.

The merge base is the translation of build/pvp82-generation/base-sources (the
PvP81 Python inputs, snapshotted before PvP82 edits); the change is the
translation of tools/pvp72_sources.  git merge-file applies only that delta to
the live src/{ui,sim/pvp}/gen file, keeping earlier hand repairs.

usage: python tools/pvp82_regenerate.py battle_view app ...   [--check]
"""
import hashlib, json, os, re, subprocess, sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
CRLF, LF = bytes([13, 10]), bytes([10])
work = root / 'build/pvp82-generation'
git = Path(r'C:\Program Files\Git\cmd\git.exe')
dual = re.compile(r'\b(pm|init_deps)_(content_assets|expansion_assets|pvp64_sprite_atlas|pvp67_assets|pvp66_icons)\b')


def translate(stage, kind, names):
    folder = work / stage / kind / 'gen'
    folder.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    env.pop('PVZ72_TRANSLATION_BASELINE', None)
    if stage == 'base':
        env['PVZ_TRANSLATION_SOURCES'] = str(work / 'base-sources')
    else:
        env.pop('PVZ_TRANSLATION_SOURCES', None)
    run = subprocess.run([sys.executable, str(root / 'tools/pvp2cpp.py'), str(folder)] + names,
                         cwd=str(root), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (work / (stage + '-' + kind + '.log')).write_bytes(run.stdout)
    if run.returncode or b'total TODO 0' not in run.stdout:
        raise RuntimeError('Generation failed: %s\n%s' % (folder, run.stdout.decode('utf8', 'replace')[-2000:]))
    for p in folder.glob('pm_*'):
        t = p.read_bytes().decode('utf8').replace(chr(13) + chr(10), chr(10))
        if kind == 'ui':
            t = dual.sub(lambda m: m[1] + '_ui_' + m[2], t)
        p.write_bytes(t.encode('utf8'))
    return folder


CONFLICT = re.compile(r'<<<<<<< [^\n]*\n(.*?)=======\r?\n(.*?)>>>>>>> [^\n]*\n', re.S)
ENTRY = re.compile(r'c\.box->fattrs\.emplace_back\(Sym\("([^"]+)"\)')


def _entries(line):
    """Split one class-registration line into its method entries by name."""
    starts = [m.start() for m in ENTRY.finditer(line)]
    out = {}
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else line.rfind(' return c;')
        out[ENTRY.match(line, s)[1]] = line[s:e]
    return out


def resolve_registrations(text, base_text):
    """Resolve conflicts that are only a hand-edited `V cls_X()` registration
    line: keep the live line and apply the method entries added or removed
    between the base and changed translations. Anything else stays a conflict."""
    def fix(m):
        ours, theirs = m[1], m[2]
        if not (ours.lstrip().startswith('V cls_') and theirs.lstrip().startswith('V cls_') and theirs.count('\n') == 1):
            raise ValueError
        head = theirs[:theirs.index('{')]
        base_line = next((l + '\n' for l in base_text.split('\n') if l.startswith(head)), None)
        if base_line is None:
            raise ValueError
        base_e, new_e = _entries(base_line), _entries(theirs)
        line = ours
        for name in base_e:
            if name not in new_e:
                cur = _entries(line)
                if name in cur:
                    line = line.replace(cur[name], '', 1)
        have = _entries(line)
        added = ''.join(new_e[n] for n in new_e if n not in base_e and n not in have and n != '__module__')
        if added:
            first = ENTRY.search(line)
            line = line[:first.start()] + added + line[first.start():]
        return line
    try:
        out = CONFLICT.sub(fix, text)
    except ValueError:
        return None
    return out if '<<<<<<<' not in out else None


def main(argv):
    check = '--check' in argv
    names = [a for a in argv if not a.startswith('--')]
    groups = {'ui': [], 'sim': []}
    for name in names:
        if (root / 'src/ui/gen' / ('pm_' + name + '.cpp')).exists():
            groups['ui'].append(name)
        elif (root / 'src/sim/pvp/gen' / ('pm_' + name + '.cpp')).exists():
            groups['sim'].append(name)
        else:
            raise SystemExit('unknown generated module: ' + name)
    records = []
    for kind, mods in groups.items():
        if not mods:
            continue
        base = translate('base', kind, mods)
        changed = translate('changed', kind, mods)
        for name in mods:
            for ext in ('h', 'cpp'):
                b = base / ('pm_' + name + '.' + ext)
                c = changed / b.name
                live = root / ('src/ui/gen' if kind == 'ui' else 'src/sim/pvp/gen') / b.name
                if not b.exists() or c.read_bytes() == b.read_bytes():
                    continue
                if CRLF in live.read_bytes():
                    # Live generated files use CRLF; merge like with like.
                    for src in (b, c):
                        data = src.read_bytes().replace(CRLF, LF).replace(LF, CRLF)
                        src.with_suffix(src.suffix + '.crlf').write_bytes(data)
                    b, c = b.with_suffix(b.suffix + '.crlf'), c.with_suffix(c.suffix + '.crlf')
                result = subprocess.run([str(git), 'merge-file', '-p', str(live), str(b), str(c)],
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                out = work / (kind + '-' + live.name + '.merged')
                out.write_bytes(result.stdout)
                if result.returncode:
                    resolved = resolve_registrations(result.stdout.decode('utf8'), b.read_bytes().decode('utf8'))
                    if resolved is not None:
                        result = subprocess.CompletedProcess(result.args, 0, resolved.encode('utf8'), b'')
                if result.returncode:
                    records.append({'file': str(live.relative_to(root)), 'conflict': str(out), 'code': result.returncode})
                    continue
                if check:
                    if live.read_bytes() != result.stdout:
                        records.append({'file': str(live.relative_to(root)), 'stale': True})
                    continue
                if live.read_bytes() != result.stdout:
                    live.write_bytes(result.stdout)
                records.append({'file': str(live.relative_to(root)), 'sha256': hashlib.sha256(result.stdout).hexdigest()})
    (work / 'merge-manifest.json').write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf8')
    bad = [r for r in records if 'conflict' in r or r.get('stale')]
    print('Merged', len(records) - len(bad), 'files; problems:', len(bad))
    for item in bad:
        print(item)
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
