"""Обучает модель на реальных ориентирах жестов со строго раздельными группами носителей."""
import json
import os
import random
from collections import Counter
from pathlib import Path
import numpy as np
from .features import prepare, FEATURE_VERSION
from .prepare_slovo import WORDS
from .slovo_data import CACHE
from .train import build_model, metrics

def split_samples(samples):
    counts=Counter(s['signer'] for s in samples if s['label']!='__none__')
    main=[p for p,n in counts.most_common()]
    train_people=set(main[:2])
    val_people={main[2]}
    known=set(WORDS)|{'__none__'}
    # Добираем покрытие валидации целыми носителями, а не отдельными клипами.
    covered={s['label'] for s in samples if s['signer'] in val_people}
    remaining=set(s['signer'] for s in samples)-train_people-val_people
    while known-covered:
        candidate=max(sorted(remaining),key=lambda p:(len({s['label'] for s in samples if s['signer']==p}&(known-covered)),p))
        new={s['label'] for s in samples if s['signer']==candidate}
        if not new&(known-covered):raise ValueError('Не удалось выделить валидацию всех классов')
        val_people.add(candidate);remaining.remove(candidate);covered|=new
    test_people=remaining
    groups={'train':train_people,'validation':val_people,'test':test_people}
    splits={key:[s for s in samples if s['signer'] in people] for key,people in groups.items()}
    # Фоновые классы могут доминировать; ограничиваем только обучение. В оценке оставляем все примеры.
    rng=random.Random(1523)
    background=[s for s in splits['train'] if s['label']=='__none__'];rng.shuffle(background)
    splits['train']=[s for s in splits['train'] if s['label']!='__none__']+background[:60]
    for key,items in splits.items():
        missing=known-{s['label'] for s in items}
        if missing:raise ValueError(f'{key}: нет классов {missing}')
    return splits,groups

def augment(x,y):
    rng=np.random.default_rng(1523);xs=[x];ys=[y]
    for _ in range(7):
        copy=x.copy()
        for offset in (0,66):
            copy[:,:,offset:offset+63]+=rng.normal(0,.015,copy[:,:,offset:offset+63].shape)
            copy[:,:,offset+63:offset+65]+=rng.normal(0,.015,(len(copy),1,2))
            present=copy[:,:,-2+(offset//66),None]
            copy[:,:,offset:offset+66]*=present
        xs.append(copy);ys.append(y)
    return np.concatenate(xs),np.concatenate(ys)

def main():
    os.environ.setdefault('TF_CPP_MIN_LOG_LEVEL','2')
    import tensorflow as tf
    tf.keras.utils.set_random_seed(1523)
    samples=[json.loads(line) for line in (CACHE/'selected.jsonl').open(encoding='utf-8')]
    splits,groups=split_samples(samples)
    labels=['__none__']+WORDS
    arrays={name:(np.stack([prepare(s) for s in records]),np.array([labels.index(s['label']) for s in records])) for name,records in splits.items()}
    train_x,train_y=arrays['train'];vx,vy=arrays['validation'];tx,ty=arrays['test']
    ax,ay=augment(train_x,train_y)
    # Сравниваем архитектуры только на валидации; отложенный тест читаем один раз после выбора.
    class BalanceScore(tf.keras.callbacks.Callback):
        def on_epoch_end(self,epoch,logs=None):
            pred=self.model(vx,training=False).numpy().argmax(axis=1)
            logs['val_macro_f1']=metrics(vy,pred,len(labels))['macro_f1']
    frequency=np.bincount(ay,minlength=len(labels));weights={i:float(len(ay)/(len(labels)*n)) for i,n in enumerate(frequency)}
    candidates=[]
    for kind in ['gru','temporal_conv','pooled']:
        tf.keras.utils.set_random_seed(1523)
        if kind=='gru':model=build_model(tf,len(labels))
        else:
            inputs=tf.keras.Input((32,134))
            if kind=='temporal_conv':
                z=tf.keras.layers.Conv1D(48,5,padding='same',activation='relu')(inputs)
                z=tf.keras.layers.Dropout(.35)(z)
                z=tf.keras.layers.Conv1D(48,3,padding='same',activation='relu')(z)
            else:z=inputs
            z=tf.keras.layers.Concatenate()([tf.keras.layers.GlobalAveragePooling1D()(z),tf.keras.layers.GlobalMaxPooling1D()(z)])
            z=tf.keras.layers.Dense(48,activation='relu',kernel_regularizer=tf.keras.regularizers.l2(.003))(z)
            z=tf.keras.layers.Dropout(.4)(z)
            outputs=tf.keras.layers.Dense(len(labels),activation='softmax')(z)
            model=tf.keras.Model(inputs,outputs)
            model.compile(optimizer=tf.keras.optimizers.Adam(.001),loss='sparse_categorical_crossentropy',metrics=['accuracy'])
        print(f'Training {kind}',flush=True)
        model.fit(ax,ay,validation_data=(vx,vy),epochs=100,batch_size=32,class_weight=weights,verbose=2,
              callbacks=[BalanceScore(),tf.keras.callbacks.EarlyStopping(monitor='val_macro_f1',mode='max',patience=18,restore_best_weights=True)])
        validation_f1=metrics(vy,model(vx,training=False).numpy().argmax(axis=1),len(labels))['macro_f1']
        candidates.append((validation_f1,kind,model))
        print(f'{kind} validation macro-F1: {validation_f1:.3f}',flush=True)
    validation_f1,architecture,model=max(candidates,key=lambda item:item[0])
    # Отказ оставляем явным; порог выбираем только по валидации и никогда не подгоняем по тесту.
    validation=model(vx,training=False).numpy();top=validation.argmax(axis=1)
    sorted_scores=np.sort(validation,axis=1);margin=sorted_scores[:,-1]-sorted_scores[:,-2]
    threshold=.8
    for t in [.5,.55,.6,.65,.7,.75,.8,.85,.9]:
        accepted=(validation.max(axis=1)>=t)&(margin>=.15)&(top!=0)
        if accepted.sum()>=10 and np.mean(top[accepted]==vy[accepted])>=.85:
            threshold=t;break
    outputs=model(tx,training=False).numpy();pred=outputs.argmax(axis=1)
    report=metrics(ty,pred,len(labels));sorted_scores=np.sort(outputs,axis=1)
    accepted=(outputs.max(axis=1)>=threshold)&(sorted_scores[:,-1]-sorted_scores[:,-2]>=.15)&(pred!=0)
    report.update({'labels':labels,'source':'Slovo official MediaPipe landmarks','feature_version':FEATURE_VERSION,
                   'architecture':architecture,'validation_candidates':{kind:score for score,kind,network in candidates},
                   'split_method':'disjoint signer groups, including validation; original train flags not used because some users overlap across them',
                   'split_signers':{k:sorted(v) for k,v in groups.items()},'counts':{k:len(v) for k,v in splits.items()},
                   'accepted_fraction':float(accepted.mean()),'accepted_accuracy':float((pred[accepted]==ty[accepted]).mean()) if accepted.any() else None,
                   'background_false_accepts':int(np.sum(accepted&(ty==0))),'threshold':threshold,
                   'per_class_support':Counter(s['label'] for s in splits['test']),
                   'note':'Изолированные жесты, экспериментальная модель. Эти результаты не измеряют непрерывную речь или качество на вашей камере.'})
    folder=Path(__file__).parent/'model'
    if (folder/'classifier.keras').exists():raise ValueError('Сохраните предыдущую модель перед обучением Slovo')
    folder.mkdir(exist_ok=True)
    model.save(folder/'classifier.keras')
    (folder/'metadata.json').write_text(json.dumps({'schema':1,'feature_version':FEATURE_VERSION,'labels':labels,'words':{w:('Фон / другой жест' if w=='__none__' else w) for w in labels},'threshold':threshold,'source':'Slovo','window_seconds':[1.0,1.7,2.5]},ensure_ascii=False,indent=2),encoding='utf-8')
    (folder/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)

if __name__=='__main__':main()
