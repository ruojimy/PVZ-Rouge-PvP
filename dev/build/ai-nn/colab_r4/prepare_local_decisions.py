"""Materialize verified local decision tensors; reuse unchanged frozen shards."""
import argparse
import json
import os
from dataclasses import fields
from pathlib import Path
from types import SimpleNamespace
import time
import numpy as np
from corpus import Decisions, load, pack_decisions, read_rows, sha256, SIDES

MATRIX_FIELDS={'candidates','mask','replacement_pos','replacement_id','comparable'}
# The only difference between these reviewed corpus revisions is whether the
# fully validated history is kept in memory. The 200-game cross-version
# smoke receipt verified folds, weights and every packed decision field.
HISTORY_RETENTION_REVISIONS={
    '49658a9ca4a159358a0d70c581372c2bb45b16aa7e4cef72404f5ad40ac82169',
    '8da7f88a9a5df36b8b7d32d88ba9b9b52870e69c43728037f008a5ab5d3a1ecd',
}

def ranges(root,manifest):
    offset=0;result={}
    for name in manifest['shards']:
        count=sum(row['split_role']=='train' for row in read_rows(root/name))
        result[name]=(offset,offset+count);offset+=count
    assert offset==manifest['games']
    return result

def packed_file(root,side,manifest):
    path=root/f'decisions-{side}.npz'
    expected=manifest['files'].get(path.name)
    if expected is None:
        rec=json.loads((root/'local-decisions-receipt.json').read_text(encoding='utf-8'))
        assert rec['manifest_sha256']==sha256(root/'manifest.json')
        expected=rec['files'][path.name]
    assert digest_match(path,expected)
    with np.load(path,allow_pickle=False) as arrays:
        return Decisions(**{f.name:arrays[f.name] for f in fields(Decisions)})

def digest_match(path,expected): return sha256(path)==expected

def merge(data,side,manifest,current_ranges,old,old_ranges,old_manifest):
    pieces=[]; reused=0; generated=0
    for name,(start,end) in current_ranges.items():
        if name in old_ranges and old_manifest['files'][name]==manifest['files'][name]:
            first,last=old_ranges[name]
            low,high=np.searchsorted(old.row,[first,last],side='left')
            kw={f.name:getattr(old,f.name)[low:high] for f in fields(Decisions)}
            kw['row']=kw['row']+(start-first)
            pieces.append(Decisions(**kw));reused+=end-start
        else:
            subset=SimpleNamespace(keys=data.keys,ids=data.ids,owner=data.owner,catalogs=data.catalogs,
                                   rows=data.rows[start:end],versions=data.versions[start:end])
            try: item=pack_decisions(subset,side)
            except ValueError as exc:
                if str(exc).startswith('No nontrivial native decisions'): continue
                raise
            item.row+=start;pieces.append(item);generated+=end-start
    width=max(int(piece.mask.sum(axis=1).max()) for piece in pieces if len(piece.row))
    count=sum(len(piece.row) for piece in pieces); result={}
    for field in fields(Decisions):
        key=field.name; exemplar=getattr(pieces[0],key)
        if key in MATRIX_FIELDS:
            fill=len(data.keys) if key=='candidates' else -1 if key=='replacement_pos' else 0
            dest=np.full((count,width),fill,dtype=exemplar.dtype)
            offset=0
            for piece in pieces:
                src=getattr(piece,key);w=min(width,src.shape[1]);dest[offset:offset+len(src),:w]=src[:,:w];offset+=len(src)
        else: dest=np.concatenate([getattr(piece,key) for piece in pieces],axis=0)
        result[key]=dest
    print('cache reuse',SIDES[side],'games',reused,'new',generated,flush=True)
    return Decisions(**result)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--input',type=Path,required=True);ap.add_argument('--reuse',type=Path);args=ap.parse_args()
    root=args.input.resolve(); manifest=json.loads((root/'manifest.json').read_text(encoding='utf-8')); manifest_sha=sha256(root/'manifest.json');start=time.monotonic();data=load(root)
    old_manifest=old_ranges=current_ranges=None
    if args.reuse:
        old_manifest=json.loads((args.reuse/'manifest.json').read_text(encoding='utf-8'))
        # Feature semantics and card identifiers must match exactly across both freezes.
        old_corpus=old_manifest['files']['corpus.py'];new_corpus=manifest['files']['corpus.py']
        assert old_corpus==new_corpus or {old_corpus,new_corpus}==HISTORY_RETENTION_REVISIONS, 'Decision packing source changed: corpus.py'
        versions=manifest.get('rule_versions',['pvp83-r2','pvp83-r3'])
        assert versions==old_manifest.get('rule_versions',['pvp83-r2','pvp83-r3']), 'Decision cache rules changed'
        for name in ('base.json',*(f'catalog-{version}.json' for version in versions)):
            assert old_manifest['files'][name]==manifest['files'][name],f'Decision packing source changed: {name}'
        old_ranges=ranges(args.reuse,old_manifest);current_ranges=ranges(root,manifest)
    receipt={'manifest_sha256':manifest_sha,'games':len(data.rows),'files':{},'decisions':{},'reuse':str(args.reuse) if args.reuse else None}
    for side,name in enumerate(SIDES):
        if args.reuse:
            old=packed_file(args.reuse,name,old_manifest);item=merge(data,side,manifest,current_ranges,old,old_ranges,old_manifest);del old
        else: item=pack_decisions(data,side)
        path=root/f'decisions-{name}.npz';tmp=path.with_suffix('.tmp.npz')
        np.savez(tmp,**{f.name:getattr(item,f.name) for f in fields(item)});os.replace(tmp,path)
        receipt['files'][path.name]=sha256(path);receipt['decisions'][name]=len(item.row);del item
        print('packed',name,receipt['decisions'][name],round(time.monotonic()-start,1),flush=True)
    receipt['elapsed_seconds']=time.monotonic()-start
    path=root/'local-decisions-receipt.json';tmp=path.with_suffix('.part');tmp.write_text(json.dumps(receipt,indent=2),encoding='utf-8');os.replace(tmp,path)
    print(json.dumps(receipt),flush=True)

if __name__=='__main__':main()
