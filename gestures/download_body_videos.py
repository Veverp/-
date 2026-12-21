"""Download a bounded training subset via HTTP Range, not the entire Slovo archive."""
import concurrent.futures
import json
import struct
import time
import zipfile
import zlib
from pathlib import Path
from urllib.request import Request,urlopen
from .slovo_data import RemoteZip,URL,CACHE
from .prepare_slovo import WORDS

def get_range(start,size):
    with urlopen(Request(URL,headers={'Range':f'bytes={start}-{start+size-1}'}),timeout=90) as response:
        if response.status!=206:raise RuntimeError('Range request ignored')
        data=response.read(size)
        if len(data)!=size:raise RuntimeError('Incomplete video download')
        return data

def main():
    records=[json.loads(line) for line in (CACHE/'selected.jsonl').open(encoding='utf-8')]
    target=[s for s in records if s['label'] in WORDS]
    background=[s for s in records if s['label']=='__none__']
    # Real, diverse negative gestures, kept separate from absence of a person.
    import random
    random.Random(1523).shuffle(background)
    target+=background[:160]
    folder=CACHE/'body_videos';folder.mkdir(exist_ok=True)
    with zipfile.ZipFile(RemoteZip()) as archive:
        infos={Path(info.filename).stem:info for info in archive.infolist() if info.filename.endswith('.mp4')}
    def download(sample):
        path=folder/(sample['id']+'.mp4')
        if path.exists():return
        info=infos[sample['id']]
        for attempt in range(3):
            try:
                header=get_range(info.header_offset,30)
                name_len,extra_len=struct.unpack_from('<HH',header,26)
                packed=get_range(info.header_offset+30+name_len+extra_len,info.compress_size)
                data=zlib.decompress(packed,-15) if info.compress_type==zipfile.ZIP_DEFLATED else packed
                if len(data)!=info.file_size or zlib.crc32(data)!=info.CRC:raise RuntimeError('ZIP checksum mismatch')
                path.write_bytes(data);return
            except Exception:
                if attempt==2:raise
                time.sleep(1)
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for index,result in enumerate(pool.map(download,target),1):
            if index%25==0:print(f'Videos {index}/{len(target)}',flush=True)
    # Hands will be extracted again, alongside pose, with the exact same web pipeline.
    manifest=[{k:s[k] for k in ('id','label','signer','official_train')} for s in target]
    (CACHE/'body_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False),encoding='utf-8')
    print(f'Ready: {len(target)} videos',flush=True)

if __name__=='__main__':main()
