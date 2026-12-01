import json
import os
import sys
from pathlib import Path
from datetime import datetime, timezone, timedelta

HERE=Path(__file__).resolve().parent
PREV=HERE.parent/'pvp79_branches'
sys.path.insert(0,str(PREV))
ROOT=HERE.parents[2]
OUT=ROOT/'test_results/ai-night-20261201'
OUT.mkdir(exist_ok=True)
BUILD=OUT/'build'
WORK=OUT/'work'
TRANSFER=ROOT/'test_results/ai-nn-pvp79-r4-branches-20261130-native/transfer-r5'
PIN=ROOT/'build/ai79-r5-transfer'
VERSION='1.6.0.79-typed.20261130-r5'
TZ=timezone(timedelta(hours=8))
END=datetime(2026,12,1,10,tzinfo=TZ).timestamp()
GIB=1024**3
LIMIT=2*GIB
FLOOR=40*GIB
def read(path):return json.loads(path.read_text(encoding='utf8'))
def save(path,obj):
    tmp=path.with_suffix(path.suffix+'.part')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    os.replace(tmp,path)
def timestamp():return datetime.now(TZ).isoformat(timespec='seconds')
RELEASE=Path(read(TRANSFER/'build.json')['data_root'])
