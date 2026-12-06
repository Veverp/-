"""Только синтетическая инженерная проверка. Производственные веса РЖЯ не создаёт."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path
import numpy as np

def main():
    import tensorflow as tf
    from . import runtime
    root=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix='rsl-smoke-') as folder:
        data=Path(folder)/'data';data.mkdir();samples=[]
        rng=np.random.default_rng(1523)
        for person in ['p01','p02','p03']:
            for label in ['hello','thanks','__none__']:
                for repeat in range(5):
                    frames=np.zeros((20,128))
                    if label!='__none__':
                        frames[:,:63]=rng.uniform(.1,.8,(20,63));frames[:,126]=1
                    samples.append({'schema':1,'id':f'{person}-{label}-{repeat}','signer':person,'label':label,'frames':frames.tolist(),'times':np.linspace(0,2.5,20).tolist()})
        (data/'samples.json').write_text(json.dumps({'samples':samples}),encoding='utf-8')
        model=Path(folder)/'model'
        subprocess.run([sys.executable,'-X','utf8','-m','gestures.train','--data',str(data),'--output',str(model),'--epochs','1'],check=True,cwd=root)
        runtime.MODEL_DIR=model
        result=runtime.predict(samples[0])
        assert len(result['candidates'])==3 and isinstance(result['accepted'],bool)
        report=json.loads((model/'report.json').read_text(encoding='utf-8'))
        assert report['counts']=={'train':15,'validation':15,'test':15}
        assert report['split_signers']['test']==['p03']
        print(f'PASS TensorFlow {tf.__version__}: training, .keras save/load, inference, identity split. Synthetic metrics do not measure RSL quality.')

if __name__=='__main__':main()
