import json
import sys
import tempfile
import unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from gestures.features import prepare
from gestures.train import load_data, metrics
from fastapi.testclient import TestClient
from server import app

def sample(label='hello',signer='person01',uid='one'):
    frames=np.zeros((20,128))
    frames[:,126]=1
    frames[:,0:63]=np.tile(np.arange(63)*0.001,(20,1))
    return {'schema':1,'id':uid,'label':label,'signer':signer,'frames':frames.tolist(),'times':np.linspace(0,2.5,20).tolist()}

class GestureTests(unittest.TestCase):
    def test_features_and_missing_hand(self):
        value=prepare(sample())
        self.assertEqual(value.shape,(32,134))
        self.assertTrue(np.all(value[:,66:132]==0))
        self.assertTrue(np.all(value[:,-2]==1))
        self.assertTrue(np.isfinite(value).all())

    def test_validation(self):
        for change in ({'schema':2},{'frames':[[0]*128]*4},{'times':[0]*20},{'frames':[[float('nan')]*128]*20}):
            s=sample();s.update(change)
            with self.assertRaises(ValueError): prepare(s)

    def test_body_recordings_can_train_and_formats_do_not_mix(self):
        from test_body_features import recording
        values=[]
        for person in ['p01','p02','p03']:
            for label in ['hello','thanks','__none__']:
                for i in range(5):values.append({**recording(),'id':f'{person}-{label}-{i}','signer':person,'label':label})
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'body.json';path.write_text(json.dumps({'samples':values}),encoding='utf-8')
            arrays,labels,words,groups=load_data(folder)
            self.assertEqual(arrays['train'][0].shape,(15,32,235))
            values.append(sample(uid='legacy'))
            path.write_text(json.dumps({'samples':values}),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'смешивать'):load_data(folder)

    def test_identity_split_and_duplicate_exports(self):
        records=[sample(label,person,f'{person}-{label}-{i}') for person in ['p01','p02','p03'] for label in ['hello','thanks','__none__'] for i in range(5)]
        with tempfile.TemporaryDirectory() as folder:
            for name in ['a','duplicate']:
                (Path(folder)/(name+'.json')).write_text(json.dumps({'samples':records}),encoding='utf-8')
            data,labels,words,groups=load_data(folder)
            self.assertEqual(sum(len(x[1]) for x in data.values()),45)
            self.assertFalse(set(groups['train'])&set(groups['test']))
            records=[r for r in records if r['signer']!='p03']
            for name in ['a','duplicate']:(Path(folder)/(name+'.json')).write_text(json.dumps({'samples':records}),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'три'): load_data(folder)

    def test_metrics(self):
        report=metrics(np.array([0,1]),np.array([0,1]),2)
        self.assertEqual(report['macro_f1'],1)

    def test_lab_and_untrained_api(self):
        api=TestClient(app)
        self.assertEqual(api.get('/lab').status_code,200)
        self.assertEqual(len(api.get('/api/gestures/vocabulary').json()),25)
        self.assertEqual(api.post('/api/gestures/predict',json=sample(),headers={'origin':'https://evil.example'}).status_code,403)
        if not api.get('/api/gestures/status').json()['available']:
            self.assertEqual(api.post('/api/gestures/predict',json=sample()).status_code,503)

if __name__=='__main__':unittest.main()
