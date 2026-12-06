import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from gestures import vocabulary_store as store
from server import app

class VocabularyTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.custom=Path(self.folder.name)/'custom.json'
        self.override=patch.object(store,'CUSTOM',self.custom)
        self.override.start()
    def tearDown(self):
        self.override.stop();self.folder.cleanup()

    def test_append_and_persistence(self):
        result=store.append_words([' Книга ', 'книга','СПАСИБО','Компьютер'])
        self.assertEqual(len(result['added']),2)
        self.assertEqual(result['skipped'],2)
        self.assertEqual(len(store.load_vocabulary()),27)
        uid=result['added'][0]['id']
        self.assertEqual(store.append_words(['КНИГА'])['added'],[])
        self.assertEqual(store.load_vocabulary()[-2]['id'],uid)

    def test_bad_file_does_not_partially_write(self):
        for value in ([],{},['Книга',123],['a'*81],['a\x00b'],['x']*501):
            with self.assertRaises(ValueError): store.append_words(value)
        self.assertFalse(self.custom.exists())

    def test_import_endpoint(self):
        client=TestClient(app)
        result=client.post('/api/gestures/vocabulary',json=['Книга','Книга'])
        self.assertEqual(result.status_code,200)
        self.assertEqual(len(result.json()['added']),1)
        self.assertEqual(len(client.get('/api/gestures/vocabulary').json()),26)
        self.assertEqual(client.post('/api/gestures/vocabulary',json=['Тест'],headers={'origin':'https://evil.example'}).status_code,403)
        self.assertEqual(client.post('/api/gestures/vocabulary',json={'words':['Тест']}).status_code,422)
        self.assertEqual(client.post('/api/gestures/vocabulary',content=b'a'*262145).status_code,413)

    def test_new_words_are_accepted_by_training(self):
        from gestures.train import load_data
        import numpy as np
        label=store.append_words(['Книга'])['added'][0]['id']
        frames=np.zeros((20,128));frames[:,126]=1
        samples=[{'schema':1,'id':f'{p}-{c}-{i}','signer':p,'label':c,'frames':frames.tolist(),'times':np.linspace(0,2.5,20).tolist()}
                 for p in ['p01','p02','p03'] for c in [label,'hello','__none__'] for i in range(5)]
        folder=Path(self.folder.name)/'data';folder.mkdir()
        (folder/'samples.json').write_text(json.dumps({'samples':samples}),encoding='utf-8')
        arrays,labels,words,groups=load_data(folder)
        self.assertIn(label,labels)
        self.assertEqual(words[label],'Книга')

if __name__=='__main__':unittest.main()
