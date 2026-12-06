"""Читает официальные метаданные набора жестов по диапазонам HTTP без скачивания архива с видео."""
import io
import json
from pathlib import Path
from urllib.request import Request, urlopen
import zipfile

URL='https://rndml-team-cv.obs.ru-moscow-1.hc.sbercloud.ru/datasets/slovo/slovo.zip'
CACHE=Path(__file__).parent/'slovo_cache'

class RemoteZip(io.RawIOBase):
    def __init__(self,url=URL):
        self.url=url;self.position=0
        with urlopen(Request(url,headers={'Range':'bytes=0-0'}),timeout=60) as response:
            if response.status!=206: raise RuntimeError('Сервер не поддерживает HTTP Range')
            self.size=int(response.headers['Content-Range'].split('/')[-1])
    def seekable(self):return True
    def tell(self):return self.position
    def seek(self,offset,whence=0):
        self.position=offset if whence==0 else self.position+offset if whence==1 else self.size+offset
        return self.position
    def read(self,size=-1):
        if size<0:size=self.size-self.position
        size=min(size,self.size-self.position)
        if size<=0:return b''
        if size>100_000_000:raise RuntimeError('Слишком большое чтение ZIP')
        headers={'Range':f'bytes={self.position}-{self.position+size-1}'}
        with urlopen(Request(self.url,headers=headers),timeout=90) as response:
            if response.status!=206:raise RuntimeError('Сервер проигнорировал HTTP Range')
            data=response.read(size)
        self.position+=len(data)
        return data

def annotations():
    CACHE.mkdir(parents=True,exist_ok=True)
    dest=CACHE/'annotations.csv'
    if not dest.exists():
        with zipfile.ZipFile(RemoteZip()) as archive:
            names=[n for n in archive.namelist() if n.endswith('annotations.csv')]
            if len(names)!=1:raise RuntimeError(f'Неоднозначная разметка: {names}')
            dest.write_bytes(archive.read(names[0]))
    return dest

if __name__=='__main__':
    path=annotations();print(path,flush=True)
    print(path.read_text(encoding='utf-8-sig')[:2500])
