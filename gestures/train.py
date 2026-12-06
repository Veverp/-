"""Запуск из основного проекта: python -m gestures.train --data data --output gestures/model"""
import argparse
import json
import os
from pathlib import Path
import numpy as np
from .features import prepare, hand_coverage, SCHEMA, STEPS, FEATURES, FEATURE_VERSION
from .vocabulary_store import load_vocabulary

def load_data(folder, minimum=5):
    vocabulary=load_vocabulary()
    words={v['id']:v['word'] for v in vocabulary}
    records=[]
    schemas=set()
    seen=set()
    for path in sorted(Path(folder).rglob('*.json')):
        payload=json.loads(path.read_text(encoding='utf-8-sig'))
        if not isinstance(payload,dict) or 'samples' not in payload:
            raise ValueError(f'{path}: нужен экспорт из лаборатории')
        for sample in payload['samples']:
            uid=sample.get('id')
            if not isinstance(uid,str) or not uid:
                raise ValueError(f'{path}: отсутствует ID записи')
            if uid in seen: continue
            seen.add(uid)
            label=sample.get('label'); signer=sample.get('signer','')
            if label not in words or not isinstance(signer,str) or not signer.strip():
                raise ValueError(f'{path}: неверная метка или ID исполнителя')
            schema=sample.get('schema');schemas.add(schema)
            if len(schemas)>1:raise ValueError('Нельзя смешивать старые записи только рук и новые записи корпуса. Глаз и плеч в старых записях нет.')
            if schema==3:
                from .features_body import prepare as body_prepare,coverage
                x=body_prepare(sample)
                if coverage(sample)[0]<.6:raise ValueError(f'{path}: недостаточно видны глаза и плечи')
            else:x=prepare(sample)
            if label!='__none__' and hand_coverage(sample)<0.3:
                raise ValueError(f'{path}: в записи {uid} почти не видны руки')
            records.append((signer,label,x))
    if not records: raise ValueError('Нет записей. Сначала экспортируйте примеры из /lab в папку data.')
    labels=sorted({r[1] for r in records})
    if '__none__' not in labels or len(labels)<3:
        raise ValueError('Нужны минимум два жеста и класс фона __none__.')
    signers=sorted({r[0] for r in records})
    if len(signers)<3: raise ValueError('Нужны минимум три реальных исполнителя: обучение, валидация, независимый тест. Не переименовывайте одного человека.')
    # Явное воспроизводимое разбиение по людям. Последние два ID полностью отложены.
    groups={'train':signers[:-2],'validation':[signers[-2]],'test':[signers[-1]]}
    arrays={}
    for split,people in groups.items():
        chosen=[r for r in records if r[0] in people]
        for person in people:
            for label in labels:
                n=sum(r[0]==person and r[1]==label for r in records)
                if n<minimum: raise ValueError(f'{person}: {words[label]} — {n} примеров, нужно минимум {minimum}.')
        arrays[split]=(np.stack([r[2] for r in chosen]),np.array([labels.index(r[1]) for r in chosen]))
    return arrays,labels,words,groups

def build_model(tf, classes, features=FEATURES):
    model=tf.keras.Sequential([
        tf.keras.layers.Input((STEPS,features)),
        tf.keras.layers.GRU(64),
        tf.keras.layers.Dropout(0.3),
        tf.keras.layers.Dense(32,activation='relu'),
        tf.keras.layers.Dense(classes,activation='softmax')])
    model.compile(optimizer=tf.keras.optimizers.Adam(0.001),loss='sparse_categorical_crossentropy',metrics=['accuracy'])
    return model

def metrics(y, predictions, classes):
    matrix=np.zeros((classes,classes),dtype=int)
    for actual,pred in zip(y,predictions): matrix[actual,pred]+=1
    f1=[]
    for i in range(classes):
        tp=matrix[i,i]; denom=matrix[i,:].sum()+matrix[:,i].sum()
        f1.append(float(2*tp/denom) if denom else 0.)
    return {'accuracy':float(np.mean(y==predictions)), 'macro_f1':float(np.mean(f1)), 'per_class_f1':f1,'confusion_matrix':matrix.tolist()}

def main():
    parser=argparse.ArgumentParser(description='Обучение отдельных жестов на точках MediaPipe')
    parser.add_argument('--data',default='data'); parser.add_argument('--output',default='gestures/model')
    parser.add_argument('--epochs',type=int,default=80); parser.add_argument('--minimum',type=int,default=5)
    args=parser.parse_args()
    if args.minimum<5 or args.epochs<1: parser.error('minimum >= 5, epochs >= 1')
    out=Path(args.output)
    if (out/'classifier.keras').exists(): raise ValueError('Модель уже существует. Выберите другую папку --output, чтобы сохранить предыдущий результат.')
    arrays,labels,words,groups=load_data(args.data,args.minimum)
    os.environ.setdefault('TF_CPP_MIN_LOG_LEVEL','2')
    import tensorflow as tf
    tf.keras.utils.set_random_seed(1523)
    width=arrays['train'][0].shape[-1]
    schema=3 if width==235 else SCHEMA
    model=build_model(tf,len(labels),width)
    x,y=arrays['train']; vx,vy=arrays['validation']
    model.fit(x,y,validation_data=(vx,vy),epochs=args.epochs,batch_size=16,
              callbacks=[tf.keras.callbacks.EarlyStopping(monitor='val_loss',patience=12,restore_best_weights=True)],verbose=2)
    validation=model(vx,training=False).numpy()
    order=np.argsort(validation,axis=1)[:,::-1]; top=order[:,0]; score=validation.max(axis=1)
    margin=score-validation[np.arange(len(vy)),order[:,1]]
    # Порог выбираем только на валидации, никогда на тесте. Нормализованные оценки не дают калиброванную уверенность.
    threshold=0.95
    for t in np.arange(0.60,0.96,0.05):
        accepted=(score>=t)&(margin>=0.15)&(top!=labels.index('__none__'))
        if accepted.sum()>=3 and np.mean(top[accepted]==vy[accepted])>=0.95 and not np.any(accepted & (vy==labels.index('__none__'))):
            threshold=round(float(t),2); break
    tx,ty=arrays['test']; output=model(tx,training=False).numpy(); predicted=output.argmax(axis=1)
    report=metrics(ty,predicted,len(labels))
    ordered=np.sort(output,axis=1)
    accepted=(output.max(axis=1)>=threshold)&((ordered[:,-1]-ordered[:,-2])>=0.15)&(predicted!=labels.index('__none__'))
    report.update({'accepted_fraction':float(accepted.mean()),'accepted_accuracy':float(np.mean(predicted[accepted]==ty[accepted])) if accepted.any() else None,
                   'background_false_accepts':int(np.sum(accepted & (ty==labels.index('__none__'))))})
    report.update({'labels':labels,'split_signers':groups,'counts':{k:len(v[1]) for k,v in arrays.items()},'threshold':threshold,
                   'note':'Качество относится только к этим исполнителям и словарю. Softmax не является гарантией правильности.'})
    out.mkdir(parents=True,exist_ok=True)
    model.save(out/'classifier.keras')
    (out/'metadata.json').write_text(json.dumps({'schema':schema,'feature_version':3 if schema==3 else FEATURE_VERSION,'features':width,'labels':labels,'words':words,'threshold':threshold},ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=='__main__':
    try: main()
    except ValueError as exc: raise SystemExit(str(exc))
