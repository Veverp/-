"""Потоковый адаптер для фиксированного эксперимента по жестам с раздельными носителями."""
from functools import lru_cache
import time

import numpy as np

from .experiment_motion import Classifier, OUT, classify
from .features_body import coverage


@lru_cache(maxsize=1)
def warmup():
    return Classifier(OUT / 'refit293.npz')


def predict(sample):
    started = time.perf_counter()
    model = warmup()
    # Проверяем исходный фрагмент целиком до выбора окон.
    full_body, full_hand = coverage(sample)
    streaming = bool(sample.get("continuous"))
    clips = []
    if streaming:
        times = np.asarray(sample["times"], dtype=float)
        used = set()
        for duration in (1., 1.7, 2.5):
            i = int(np.searchsorted(times, times[-1] - duration))
            if i in used or len(times) - i < 10 or times[-1] - times[i] < .5:
                continue
            used.add(i)
            clips.append({**sample, "frames": sample["frames"][i:], "times": sample["times"][i:]})
    if not clips:
        clips = [sample]
    scores = model.scores(clips)
    winners = classify(scores, model.threshold)
    confidence = scores[:, 1:].max(axis=1)
    for i, clip in enumerate(clips):
        body, hand = (full_body, full_hand) if clip is sample else coverage(clip)
        if body < .6 or hand < .3:
            winners[i] = 0
    votes = np.bincount(winners, minlength=len(model.labels))
    # Если два окна согласны, одно сильное, но нерелевантное окно их не перебьёт.
    best = int(votes.argmax())
    index = int(np.argmax(np.where(winners == best, confidence, -np.inf)))
    ranked = scores[index].argsort()[::-1]
    margin = float(scores[index, ranked[0]] - scores[index, ranked[1]]) if len(ranked) > 1 else 0.0
    accepted = bool(
        best
        and full_body >= .6
        and full_hand >= .3
        and float(scores[index, best]) >= model.threshold
        and margin >= 0.05
        and (not streaming or votes[best] >= 2)
    )
    if full_body < .6 or full_hand < .3:
        reason = "Не видно плеч или рук"
    elif not best:
        reason = "Не уверена в этом слове"
    elif margin < 0.05:
        reason = "Жест похож сразу на несколько слов"
    elif streaming and votes[best] < 2:
        reason = "Жест похож сразу на несколько слов"
    else:
        reason = None
    ranking = ranked[:3]
    return dict(word=model.labels[best] if accepted else "Не уверена - покажи жест",
                label=model.labels[best], accepted=accepted, windows=len(clips),
                agreement=int(votes[best]), threshold=model.threshold,
                body_coverage=full_body, hand_coverage=full_hand,
                margin=margin,
                reason=reason,
                inference_ms=round((time.perf_counter()-started)*1000,1),
                score_kind="similarity",
                candidates=[dict(word=model.labels[j] if j else "Другое слово",
                                 score=float(scores[index, j])) for j in ranking])
