"""Download only one training reference per class, with upstream license copies."""
import json
import zipfile
from pathlib import Path
from urllib.request import urlopen
from .slovo_data import RemoteZip, CACHE
from .train_slovo import split_samples
from .prepare_slovo import WORDS

def main():
    samples=[json.loads(line) for line in (CACHE/'selected.jsonl').open(encoding='utf-8')]
    splits,groups=split_samples(samples)
    dest=Path(__file__).resolve().parents[1]/'static/slovo_examples';dest.mkdir(exist_ok=True)
    items=[]
    with zipfile.ZipFile(RemoteZip()) as archive:
        names={Path(name).stem:name for name in archive.namelist() if name.endswith('.mp4')}
        for index,word in enumerate(WORDS):
            sample=next(s for s in splits['train'] if s['label']==word)
            filename=f'{index:02}.mp4';path=dest/filename
            if not path.exists():path.write_bytes(archive.read(names[sample['id']]));print(word,path.stat().st_size,flush=True)
            items.append({'word':word,'url':'/static/slovo_examples/'+filename,'sample_id':sample['id'],'split':'training reference, not an independent evaluation'})
    (dest/'index.json').write_text(json.dumps(items,ensure_ascii=False,indent=2),encoding='utf-8')
    for language in ['en_us','ru']:
        path=dest/f'license_{language}.pdf'
        if not path.exists():
            with urlopen(f'https://raw.githubusercontent.com/hukenovs/slovo/main/license/{language}.pdf',timeout=30) as response:path.write_bytes(response.read())
    (dest/'ATTRIBUTION.txt').write_text('Slovo: Russian Sign Language Dataset. Alexander Kapitanov, Karina Kvanchiani, Alexander Nagaev, Elizaveta Petrova. ICVS 2023. https://github.com/hukenovs/slovo\nSource: official slovo.zip and slovo_mediapipe.json. See license_en_us.pdf and license_ru.pdf. References are training examples, not evidence of accuracy.\n',encoding='utf-8')

if __name__=='__main__':main()
