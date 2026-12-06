import json
import threading
import time
from pathlib import Path
from .features import prepare, hand_coverage, FEATURE_VERSION

MODEL_DIR = Path(__file__).parent / 'model'
_model = None
_metadata = None
_infer = None
_lock = threading.Lock()

def model_status():
    return {'available': (MODEL_DIR/'classifier.keras').is_file() and (MODEL_DIR/'metadata.json').is_file(),
            'message':'Для распознавания сначала соберите примеры и обучите модель.'}

def warmup():
    metadata=json.loads((MODEL_DIR/'metadata.json').read_text(encoding='utf-8'))
    if metadata.get('schema')==3:
        frames=[[0.]*260 for _ in range(12)]
        sample={'schema':3,'aspect':4/3,'frames':frames,'times':[i/10 for i in range(12)]}
    else:
        frames=[[0.]*128 for _ in range(12)]
        sample={'schema':1,'frames':frames,'times':[i/10 for i in range(12)]}
    predict(sample)

def predict(sample):
    global _model, _metadata, _infer
    with _lock:
        started=time.perf_counter()
        if not model_status()['available']:
            raise FileNotFoundError('Модель ещё не обучена. Сначала соберите примеры и запустите обучение.')
        if _model is None:
            import tensorflow as tf
            _metadata = json.loads((MODEL_DIR/'metadata.json').read_text(encoding='utf-8'))
            if _metadata.get('schema') not in (1,3):
                raise ValueError('Версия модели несовместима с записями')
            expected=3 if _metadata['schema']==3 else FEATURE_VERSION
            if _metadata.get('feature_version') != expected:
                raise ValueError('Нужно переобучить модель для текущей версии обработки точек')
            _model = tf.keras.models.load_model(MODEL_DIR/'classifier.keras',compile=False)
            width=int(_model.input_shape[-1])
            _infer=tf.function(lambda x:_model(x,training=False),input_signature=[tf.TensorSpec([None,32,width],tf.float32)])
            _infer(tf.zeros([3,32,width],tf.float32))
        import numpy as np
        if sample.get('schema')!=_metadata['schema']:raise ValueError('Формат записи не соответствует модели. Обновите страницу или выберите совместимую модель.')
        if _metadata['schema']==3:
            from .features_body import prepare as preprocess,coverage
        else:preprocess=prepare
        # Проверяем весь вход целиком до выбора суффиксов.
        preprocess(sample)
        clips=[sample]
        if sample.get('continuous'):
            clips=[];seen=set();times=np.asarray(sample['times'])
            for seconds in _metadata.get('window_seconds',[1.0,1.7,2.5]):
                index=int(np.searchsorted(times,times[-1]-seconds))
                if index in seen or len(times)-index<10:continue
                seen.add(index)
                if times[-1]-times[index]<.5:continue
                clips.append({**sample,'frames':sample['frames'][index:],'times':sample['times'][index:]})
            if not clips:clips=[sample]
        batch=np.stack([preprocess(clip) for clip in clips])
        predictions=_infer(batch).numpy()
        # Сравниваем поддержку известных классов по окнам. Фон остаётся отдельным конкурентом.
        known=[i for i,label in enumerate(_metadata['labels']) if label!='__none__']
        best_window=int(predictions[:,known].max(axis=1).argmax())
        scores=predictions[best_window]
        order = scores.argsort()[::-1]
        best, second = int(order[0]),int(order[1])
        label = _metadata['labels'][best]
        agreement=int(np.sum(predictions.argmax(axis=1)==best))
        body_coverage,hand_fraction=coverage(clips[best_window]) if _metadata['schema']==3 else (1.,hand_coverage(clips[best_window]))
        accepted = label != '__none__' and body_coverage>=.6 and hand_fraction >= 0.3 and float(scores[best]) >= _metadata['threshold'] and float(scores[best]-scores[second]) >= 0.15
        if sample.get('continuous'):accepted=accepted and agreement>=2
        return {'accepted':accepted, 'word':_metadata['words'][label] if accepted else 'Не уверен — повторите жест',
                'body_coverage':body_coverage,'agreement':agreement,'reason':'Не видны глаза или плечи' if body_coverage<.6 else None,
                'label':label,'inference_ms':round((time.perf_counter()-started)*1000,1),'windows':len(clips),
                'score':float(scores[best]), 'threshold':_metadata['threshold'],
                'candidates':[{'word':_metadata['words'][_metadata['labels'][int(i)]], 'score':float(scores[i])} for i in order[:3]]}
