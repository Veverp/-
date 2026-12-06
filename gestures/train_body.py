"""Обучает модели в координатах относительно глаз и плеч, сохраняя прежнее разбиение по носителям."""
import json
import os
from collections import Counter
from pathlib import Path
import numpy as np
from .features_body import prepare,coverage,FEATURES
from .slovo_data import CACHE
from .prepare_slovo import WORDS
from .train import metrics

SYMMETRY=[0,4,5,6,1,2,3,8,7,10,9,12,11,14,13,16,15,18,17,20,19,22,21,24,23,26,25,28,27,30,29,32,31]

def mirror(sample):
    frames=np.asarray(sample['frames'],dtype=np.float32).copy()
    hands=frames[:,:126].reshape(-1,2,21,3);hands[:,:,:,0]=1-hands[:,:,:,0]
    frames[:,:126]=hands[:,::-1,:,:].reshape(-1,126)
    frames[:,126:128]=frames[:,126:128][:,::-1]
    pose=frames[:,128:].reshape(-1,33,4);pose[:,:,0]=1-pose[:,:,0]
    frames[:,128:]=pose[:,SYMMETRY,:].reshape(-1,132)
    return {**sample,'frames':frames.tolist()}

def main():
    os.environ.setdefault('TF_CPP_MIN_LOG_LEVEL','2')
    import tensorflow as tf
    tf.keras.utils.set_random_seed(1523)
    baseline_folder=Path(__file__).parent/'model_hand_only'
    if not baseline_folder.exists():baseline_folder=Path(__file__).parent/'model'
    groups=json.loads((baseline_folder/'report.json').read_text(encoding='utf-8'))['split_signers']
    labels=['__none__']+WORDS;splits={key:[] for key in groups};excluded=[]
    for path in sorted((CACHE/'body_points').glob('*.json')):
        sample=json.loads(path.read_text(encoding='utf-8'))
        body,hands=coverage(sample)
        if body<.6 or hands<.3:excluded.append(sample['id']);continue
        for key,people in groups.items():
            if sample['signer'] in people:splits[key].append(sample);break
    for key,samples in splits.items():
        missing=set(labels)-{s['label'] for s in samples}
        if missing:raise ValueError(f'{key}: missing {missing}')
    arrays={key:(np.stack([prepare(s) for s in values]),np.array([labels.index(s['label']) for s in values])) for key,values in splits.items()}
    x,y=arrays['train'];vx,vy=arrays['validation'];tx,ty=arrays['test']
    mirrored=np.stack([prepare(mirror(s)) for s in splits['train']])
    base=np.concatenate([x,mirrored]);base_y=np.concatenate([y,y]);rng=np.random.default_rng(1523)
    ax=[base];ay=[base_y]
    for _ in range(5):
        noisy=base.copy()
        # Шум только по видимым признакам; явные маски оставляем точными.
        for h in range(2):noisy[:,:,h*105:(h+1)*105]+=rng.normal(0,.01,noisy[:,:,h*105:(h+1)*105].shape)*base[:,:,210+h,None]
        ax.append(noisy);ay.append(base_y)
    ax=np.concatenate(ax);ay=np.concatenate(ay)
    weights={i:float(len(ay)/(len(labels)*n)) for i,n in enumerate(np.bincount(ay,minlength=len(labels)))}
    class ValidationScore(tf.keras.callbacks.Callback):
        def on_epoch_end(self,epoch,logs=None):logs['val_macro_f1']=metrics(vy,self.model(vx,training=False).numpy().argmax(axis=1),len(labels))['macro_f1']
    candidates=[]
    for kind in ['body_conv','body_gru']:
        tf.keras.utils.set_random_seed(1523)
        inputs=tf.keras.Input((32,FEATURES))
        if kind=='body_conv':
            z=tf.keras.layers.Conv1D(48,5,padding='same',activation='relu')(inputs)
            z=tf.keras.layers.Dropout(.35)(z)
            z=tf.keras.layers.Conv1D(48,3,padding='same',activation='relu')(z)
            z=tf.keras.layers.Concatenate()([tf.keras.layers.GlobalAveragePooling1D()(z),tf.keras.layers.GlobalMaxPooling1D()(z)])
        else:z=tf.keras.layers.GRU(64,dropout=.2)(inputs)
        z=tf.keras.layers.Dense(48,activation='relu',kernel_regularizer=tf.keras.regularizers.l2(.003))(z)
        z=tf.keras.layers.Dropout(.4)(z)
        model=tf.keras.Model(inputs,tf.keras.layers.Dense(len(labels),activation='softmax')(z))
        model.compile(optimizer=tf.keras.optimizers.Adam(.001),loss='sparse_categorical_crossentropy',metrics=['accuracy'])
        print(f'{kind}: train={len(x)}, validation={len(vx)}, test={len(tx)}, excluded={len(excluded)}',flush=True)
        model.fit(ax,ay,validation_data=(vx,vy),epochs=110,batch_size=32,class_weight=weights,verbose=2,
                  callbacks=[ValidationScore(),tf.keras.callbacks.EarlyStopping(monitor='val_macro_f1',mode='max',patience=20,restore_best_weights=True)])
        score=metrics(vy,model(vx,training=False).numpy().argmax(axis=1),len(labels))['macro_f1']
        candidates.append((score,kind,model));print(kind,'validation macro-F1',score,flush=True)
    best_score,kind,model=max(candidates,key=lambda item:item[0])
    validation=model(vx,training=False).numpy()
    # Порог уверенности выбираем только по валидации. Запасной вариант намеренно строгий.
    top=validation.argmax(axis=1);ordered=np.sort(validation,axis=1);margin=ordered[:,-1]-ordered[:,-2]
    threshold=.95;threshold_validated=False
    for t in [.5,.55,.6,.65,.7,.75,.8,.85,.9,.95]:
        accepted=(validation.max(axis=1)>=t)&(margin>=.15)&(top!=0)
        if accepted.sum()>=10 and np.mean(top[accepted]==vy[accepted])>=.85:
            threshold=t;threshold_validated=True;break
    outputs=model(tx,training=False).numpy();pred=outputs.argmax(axis=1);ordered=np.sort(outputs,axis=1)
    accepted=(outputs.max(axis=1)>=threshold)&(ordered[:,-1]-ordered[:,-2]>=.15)&(pred!=0)
    report=metrics(ty,pred,len(labels))
    # Парное сравнение на тех же видео, которые сохранились в конвейере с позой.
    legacy={s['id']:s for s in [json.loads(line) for line in (CACHE/'selected.jsonl').open(encoding='utf-8')]}
    from .features import prepare as prepare_legacy
    baseline=tf.keras.models.load_model(baseline_folder/'classifier.keras',compile=False)
    legacy_x=np.stack([prepare_legacy(legacy[s['id']]) for s in splits['test']])
    baseline_pred=baseline(legacy_x,training=False).numpy().argmax(axis=1)
    paired=metrics(ty,baseline_pred,len(labels))
    legacy_validation=np.stack([prepare_legacy(legacy[s['id']]) for s in splits['validation']])
    paired_validation=metrics(vy,baseline(legacy_validation,training=False).numpy().argmax(axis=1),len(labels))
    report.update({'labels':labels,'source':'Slovo original videos, hands and pose re-extracted together','schema':3,'feature_version':3,
                   'architecture':kind,'validation_candidates':{name:score for score,name,m in candidates},
                   'split_signers':groups,'counts':{key:len(values) for key,values in splits.items()},
                   'excluded_body_or_hands':len(excluded),'test_ids':[s['id'] for s in splits['test']],
                   'paired_baseline':paired,'paired_baseline_validation':paired_validation,'threshold':threshold,'threshold_validated':threshold_validated,
                   'accepted_fraction':float(accepted.mean()),'accepted_accuracy':float((pred[accepted]==ty[accepted]).mean()) if accepted.any() else None,
                   'background_false_accepts':int(np.sum(accepted&(ty==0))),
                   'coordinate_system':'eye midpoint origin, shoulder-width scale, shoulder-aligned axes; hand local z kept separate',
                   'augmentation':'training only: horizontal mirror with anatomical hand/pose swap, coordinate noise; only these 20 non-left/right labels',
                   'note':'Test uses isolated videos of unseen signers. Continuous webcam quality is not established.'})
    folder=Path(__file__).parent/'model_body'
    if folder.exists():raise ValueError('model_body already exists')
    folder.mkdir();model.save(folder/'classifier.keras')
    (folder/'metadata.json').write_text(json.dumps({'schema':3,'feature_version':3,'features':FEATURES,'labels':labels,'words':{w:('Фон / другой жест' if w=='__none__' else w) for w in labels},'threshold':threshold,'source':'Slovo, eyes+shoulders relative','window_seconds':[1.,1.7,2.5]},ensure_ascii=False,indent=2),encoding='utf-8')
    (folder/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({key:report[key] for key in ['accuracy','macro_f1','accepted_accuracy','accepted_fraction','counts','paired_baseline','threshold']},ensure_ascii=False,indent=2),flush=True)

if __name__=='__main__':main()
