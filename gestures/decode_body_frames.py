"""Декодирует исходные клипы один раз, чтобы не делать тысячи медленных перемоток в браузере."""
import concurrent.futures
import json
from pathlib import Path
import cv2
import numpy as np
from .slovo_data import CACHE

def main():
    cv2.setNumThreads(1)
    manifest=json.loads((CACHE/'body_manifest.json').read_text(encoding='utf-8'))
    todo=[s for s in manifest if not (CACHE/'body_points'/f"{s['id']}.json").exists()]
    def decode(sample):
        folder=CACHE/'body_frames'/sample['id'];folder.mkdir(parents=True,exist_ok=True)
        if len(list(folder.glob('*.jpg')))==16:return
        cap=cv2.VideoCapture(str(CACHE/'body_videos'/f"{sample['id']}.mp4"))
        count=int(cap.get(cv2.CAP_PROP_FRAME_COUNT));indices=np.linspace(max(0,int(count*.02)),max(0,min(count-1,int(count*.98))),16).round().astype(int)
        index=0;number=0
        while True:
            ok,frame=cap.read()
            if not ok:break
            while number<16 and indices[number]==index:
                height,width=frame.shape[:2];scale=min(1.,640/max(height,width))
                image=cv2.resize(frame,(round(width*scale),round(height*scale)))
                success,encoded=cv2.imencode('.jpg',image,[cv2.IMWRITE_JPEG_QUALITY,95])
                if not success:raise RuntimeError('JPEG encoding failed')
                (folder/f'{number:02}.jpg').write_bytes(encoded.tobytes());number+=1
            index+=1
        cap.release()
        if number!=16:raise RuntimeError(f"Incomplete video {sample['id']}: {number}")
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for i,_ in enumerate(pool.map(decode,todo),1):
            if i%50==0:print(f'Decoded {i}/{len(todo)}',flush=True)

if __name__=='__main__':main()
