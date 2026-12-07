"""Merge packed danger datasets: python danger_merge.py OUT IN1 IN2 ... -> OUT/data.npz"""
from pathlib import Path
import sys
import numpy as np

out = Path(sys.argv[1]);out.mkdir(parents=True, exist_ok=True)
parts = [np.load(Path(p) / 'data.npz') for p in sys.argv[2:]]
vocab = sorted(set().union(*[set(map(str, z['vocab'])) for z in parts]))
H, X, R, B, O, Y, G = [], [], [], [], [], [], []
so = go = 0
for z in parts:
    v = [str(x) for x in z['vocab']];remap = np.asarray([vocab.index(x) for x in v], np.int32)
    H.append(z['head']);X.append(z['ctx']);R.append(z['rows']);B.append(remap[z['behavior']] if len(z['behavior']) else z['behavior'])
    O.append(z['owner'] + so);Y.append(z['y']);G.append(z['game'] + go)
    so += len(z['y']);go += int(z['game'].max()) + 1
np.savez_compressed(out / 'data.npz', head=np.concatenate(H), ctx=np.concatenate(X), rows=np.concatenate(R),
                    behavior=np.concatenate(B).astype(np.int32), owner=np.concatenate(O), y=np.concatenate(Y),
                    game=np.concatenate(G), vocab=np.asarray(vocab))
print(dict(samples=so, games=go, vocab=len(vocab)))
