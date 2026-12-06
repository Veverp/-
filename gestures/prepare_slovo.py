"""Потоково читает официальные разметки движений; оставляет только 20 слов и неизвестные жесты."""
import csv
import json
import random
from pathlib import Path
from urllib.request import urlopen
import ijson
import numpy as np
from .slovo_data import annotations, CACHE

LANDMARKS='https://rndml-team-cv.obs.ru-moscow-1.hc.sbercloud.ru/datasets/slovo/slovo_mediapipe.json'
WORDS=['да','я','ты','мы','знать','хотеть','вода','пить','дом','школа','друг','хорошо','есть','работать','книга','сегодня','время','семья','мать','отец']

def convert(record):
    frames=[]
    for frame in record:
        row=[0.]*128
        for i,name in enumerate(['hand 1','hand 2']):
            points=frame.get(name)
            if not isinstance(points,list) or len(points)!=21:continue
            coords=[float(p[c]) for p in points for c in ('x','y','z')]
            if not np.isfinite(coords).all():continue
            row[i*63:(i+1)*63]=coords;row[126+i]=1.
        frames.append(row)
    if not 10<=len(frames)<=240:return None
    if np.mean([r[126]+r[127]>0 for r in frames])<.3:return None
    return frames

def main():
    rows=list(csv.DictReader(annotations().open(encoding='utf-8-sig'),delimiter='\t'))
    targets={r['attachment_id']:r for r in rows if r['text'] in WORDS}
    others=[r for r in rows if r['text'] not in WORDS and len(r['text'])>1]
    random.Random(1523).shuffle(others)
    targets.update({r['attachment_id']:r for r in others[:500]})
    dest=CACHE/'selected.jsonl'
    if dest.exists():print(f'Using {dest}',flush=True);return
    path=dest.with_suffix('.tmp');kept=0;total=0
    with urlopen(LANDMARKS,timeout=120) as response,path.open('w',encoding='utf-8') as output:
        for uid,record in ijson.kvitems(response,'',use_float=True):
            total+=1
            if uid in targets:
                frames=convert(record)
                if frames is not None:
                    meta=targets[uid]
                    sample={'schema':1,'id':uid,'label':meta['text'] if meta['text'] in WORDS else '__none__',
                            'signer':meta['user_id'],'official_train':meta['train']=='True',
                            'frames':frames,'times':np.linspace(0,2.5,len(frames)).tolist()}
                    output.write(json.dumps(sample,ensure_ascii=False)+'\n');kept+=1
            if total%1000==0:print(f'Parsed {total}/20400; retained {kept}',flush=True)
    path.replace(dest)
    print(f'Saved {kept} real samples to {dest}',flush=True)

if __name__=='__main__':main()
