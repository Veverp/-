"""Сравнивает классификатор по ориентирам с фиксированным разбиением набора данных. Модель не перезаписывается."""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
from pathlib import Path
import json
import numpy as np
from .features_body import prepare, coverage
def mirror(sample):
    from .train_body import mirror as _mirror
    return _mirror(sample)
from .train import metrics

ROOT = Path(__file__).parent
REFERENCE = json.loads((ROOT / "model/report.json").read_text(encoding="utf-8"))
LABELS = REFERENCE["labels"]
SPLITS = REFERENCE["split_signers"]


def load_groups(names):
    owner = {person: group for group, ids in SPLITS.items() for person in ids}
    assert len(owner) == sum(map(len, SPLITS.values()))
    groups = {name: [] for name in names}
    for path in sorted((ROOT / "slovo_cache/body_points").glob("*.json")):
        s = json.loads(path.read_bytes())
        key = owner[s["signer"]]
        if key not in groups:
            continue
        body, hands = coverage(s)
        if body >= .6 and hands >= .3:
            groups[key].append(s)
    for name, samples in groups.items():
        assert len(samples) == REFERENCE["counts"][name]
        if name == 'test':
            assert [s['id'] for s in samples] == REFERENCE['test_ids']
    return groups


def labels(samples):
    return np.array([LABELS.index(s["label"]) for s in samples])


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-5)


def descriptors(x, style="mean"):
    # Восстанавливаем 21 сустав каждой руки в локальных координатах и координатах тела.
    h = x[:, :210].reshape(32, 2, 105)
    xyz = h[:, :, :63].reshape(32, 2, 21, 3)
    xy = h[:, :, 63:].reshape(32, 2, 21, 2)
    palm = xy[:, :, [0, 5, 9, 13, 17]].mean(2)
    palm_width = np.linalg.norm(xyz[:, :, 5] - xyz[:, :, 17], axis=-1)
    palm_len = np.linalg.norm(xyz[:, :, 9], axis=-1)
    shape = np.clip(xyz / np.maximum((palm_len + palm_width)[...,None,None], .01), -2, 2)
    # Направления фаланг и расстояния от каждого кончика пальца до остальных.
    joints = xyz[:, :, 1:].reshape(32, 2, 5, 4, 3)
    bones = unit(np.diff(joints, axis=3))
    tips = shape[:, :, [4, 8, 12, 16, 20]]
    i, j = np.triu_indices(5, 1)
    distances = np.linalg.norm(tips[:, :, i] - tips[:, :, j], axis=-1)
    bends = (bones[:, :, :, 1:] * bones[:, :, :, :-1]).sum(-1)
    # Предпочитаем руки выше нижней части туловища; усредняем по рукам, чтобы пережить перестановку слотов.
    weight = x[:, 210:212] * np.clip((1.55 - palm[:, :, 1]) / .65, .05, 1.)
    if style == "active":
        # Вторая рука может просто опираться и попадать в нижнюю часть кадра.
        height = np.where(weight > 0, palm[:,:,1], 10.)
        weight *= np.exp(-3. * (height-height.min(1,keepdims=True)))
    total = np.maximum(weight.sum(1, keepdims=True), .01)
    def pool(values):
        return (values.reshape(32, 2, -1) * weight[...,None]).sum(1) / total
    local = np.hstack([pool(shape), pool(bones)*.55, pool(bends), pool(distances)])
    loc = np.hstack([pool(xy[:, :, [0,4,8,12,16,20]]),
                     np.abs(palm[:,0]-palm[:,1]) * weight.prod(1,keepdims=True),
                     weight.min(1,keepdims=True)])
    if style == "active":
        # Форма руки, контакты и ориентация без зависимости от переноса.
        ii,jj = np.triu_indices(21,1)
        pair = np.linalg.norm(shape[:,:,ii]-shape[:,:,jj],axis=-1)
        local = np.hstack([local, .55*pool(pair)])
        loc = np.hstack([loc, pool(xy) * .55])
    good = weight.max(1) > .15
    if good.sum() < 2:
        good = weight.max(1) > 0
    if not good.any():
        good[:] = True
    def summarise(a):
        a = a[good]
        phase = np.linspace(0,1,len(a))
        chunks = [np.average(a, axis=0, weights=np.exp(-((phase-t)/.24)**2)) for t in (.2,.5,.8)]
        return np.hstack([*chunks, a.std(0), chunks[-1]-chunks[0]])
    return summarise(local), summarise(loc)


def encode(samples, style='mean'):
    pairs = [prepare(t) for s in samples for t in (s, mirror(s))]
    shape, pos = zip(*(descriptors(x, style) for x in pairs))
    return np.array(shape), np.array(pos)


def distance(a, b):
    return np.maximum((a*a).sum(1)[:,None] + (b*b).sum(1) - 2*a@b.T, 0.)


def distances(train, query, norms=None):
    out = []
    for i,(a,b) in enumerate(zip(train, query)):
        norm = np.median(distance(a,a)) if norms is None else norms[i]
        out.append(distance(b,a) / norm)
    return out


def kernel(ds, mix, gamma):
    d = (1-mix)*ds[0] + mix*ds[1]
    # Учёт и левой, и правой версии выполнения сохраняет исходную метку.
    return np.exp(-gamma*d).reshape(len(d)//2,2,d.shape[1]//2,2).mean((1,3))


def fit(train, y):
    ds = distances(train,train)
    params = []
    for mix, gamma in [(.2, 1.), (.5, 2.), (.65, 4.)]:
        gram = kernel(ds, mix, gamma)
        target = np.eye(len(LABELS))[y]
        coef = np.linalg.solve(gram + .12*np.eye(len(y)), target)
        params.append((mix, gamma, coef))
    return params


def predict(params, train, query, norms=None):
    ds = distances(train, query, norms)
    return np.mean([kernel(ds,m,g) @ c for m,g,c in params], axis=0)


def summary(y, pred):
    scores = metrics(y,pred,len(LABELS))
    return dict(macro_f1=scores['macro_f1'], accuracy=scores['accuracy'],
                correct=int((y==pred).sum()), false_words=int(((y==0)&(pred!=0)).sum()),
                missed=int(((y!=0)&(pred==0)).sum()))

OUT = ROOT / 'motion_trial'


def classify(scores, threshold):
    # Сырые оценки гребневой модели — это меры похожести, а не оценка вероятности.
    pred = scores.argmax(1)
    pred[scores[:, 1:].max(1) < threshold] = 0
    return pred


def grouped_scores(samples, y, folds, style):
    x = encode(samples, style)
    scores = np.zeros((len(samples), len(LABELS)))
    for i in np.unique(folds):
        held = folds == i
        # Обе версии по ведущей руке всегда остаются в одной и той же части разбиения.
        tr = [a[(~held).repeat(2)] for a in x]
        va = [a[held.repeat(2)] for a in x]
        scores[held] = predict(fit(tr, y[~held]), tr, va)
    return scores


def select(samples):
    folds = np.array([0 if s['signer'] in SPLITS['validation']
                      else 1 + SPLITS['train'].index(s['signer']) for s in samples])
    y = labels(samples)
    candidates = []
    for style in ('mean', 'active'):
        scores = grouped_scores(samples, y, folds, style)
        for t in (0., .1, .15, .2, .25, .3, .35, .4):
            pred = classify(scores, t)
            per_fold = [summary(y[folds==i],pred[folds==i]) for i in range(3)]
            candidates.append(dict(style=style, threshold=t, folds=per_fold,
                                   pooled=summary(y,pred)))
    best = max(candidates, key=lambda a:a['pooled']['macro_f1'])
    return best, candidates


def save(name, samples, config):
    x = encode(samples, config['style'])
    params = fit(x, labels(samples))
    norms = [np.median(distance(z,z)) for z in x]
    np.savez_compressed(OUT / (name+'.npz'), shape=x[0], pos=x[1], norms=norms,
                        mixes=[p[0] for p in params], gammas=[p[1] for p in params],
                        coefs=[p[2] for p in params], threshold=config['threshold'],
                        style=config['style'], labels=LABELS, ids=[s['id'] for s in samples])


class Classifier:
    def __init__(self, path):
        with np.load(path, allow_pickle=False) as z:
            self.x = z['shape'], z['pos']
            self.style = str(z['style'])
            self.norms = z['norms']
            self.threshold = float(z['threshold'])
            self.params = list(zip(z['mixes'],z['gammas'],z['coefs']))
            self.labels = z['labels'].tolist()
            self.ids = set(z['ids'].tolist())
        assert self.labels == LABELS

    def scores(self, samples):
        return predict(self.params, self.x, encode(samples,self.style), self.norms)

    def words(self, samples):
        return [self.labels[i] for i in classify(self.scores(samples),self.threshold)]


def train_models():
    groups = load_groups(['train','validation'])
    items = groups['train'] + groups['validation']
    best, candidates = select(items)
    OUT.mkdir(exist_ok=True)
    save('train207', groups['train'], best)
    save('refit293', items, best)
    result = dict(selection='Pooled out-of-fold macro-F1 on development signers only',
                  folds=['validation pair', 'first training signer', 'second training signer'],
                  chosen=best, candidates=candidates)
    (OUT/'selection.json').write_text(json.dumps(result, indent=2),encoding='utf-8')
    print(best,flush=True)


def evaluate():
    samples = load_groups(['test'])['test']
    y = labels(samples)
    report = dict(labels=LABELS, test_ids=[s['id'] for s in samples],
                  baseline={k:REFERENCE[k] for k in ('macro_f1','accuracy','confusion_matrix')})
    for name in ('train207','refit293'):
        model = Classifier(OUT/(name+'.npz'))
        assert not model.ids.intersection(report['test_ids'])
        raw = model.scores(samples)
        pred = classify(raw, model.threshold)
        report[name] = dict(metrics(y, pred, len(LABELS)), **{
            'summary':summary(y,pred), 'raw_argmax':summary(y,raw.argmax(1)),
            'predictions':pred.tolist(), 'threshold':model.threshold, 'style':model.style})
        print(name, report[name]['summary'], 'raw', report[name]['raw_argmax'])
    (OUT/'evaluation.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['train','evaluate'])
    if parser.parse_args().action == 'train':
        train_models()
    else:
        evaluate()

