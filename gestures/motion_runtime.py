"""Streaming adapter for the fixed, signer-disjoint motion experiment."""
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
    # Validate the uncut input before taking any windows.
    full_coverage = coverage(sample)
    streaming = bool(sample.get('continuous'))
    clips = []
    if streaming:
        times = np.asarray(sample['times'], dtype=float)
        used = set()
        for duration in (1., 1.7, 2.5):
            i = int(np.searchsorted(times, times[-1] - duration))
            if i in used or len(times) - i < 10 or times[-1] - times[i] < .5:
                continue
            used.add(i)
            clips.append({**sample, 'frames': sample['frames'][i:], 'times': sample['times'][i:]})
    if not clips:
        clips = [sample]
    scores = model.scores(clips)
    winners = classify(scores, model.threshold)
    confidence = scores[:, 1:].max(axis=1)
    for i, clip in enumerate(clips):
        body, hand = full_coverage if clip is sample else coverage(clip)
        if body < .6 or hand < .3:
            winners[i] = 0
    votes = np.bincount(winners, minlength=len(model.labels))
    # If two windows agree, a single strong but unrelated window cannot override them.
    best = int(votes.argmax())
    index = int(np.argmax(np.where(winners == best, confidence, -np.inf)))
    accepted = bool(best and (not streaming or votes[best] >= 2))
    ranking = scores[index].argsort()[::-1][:3]
    return dict(word=model.labels[best] if accepted else 'Не уверен — повторите жест',
                label=model.labels[best], accepted=accepted, windows=len(clips),
                agreement=int(votes[best]), threshold=model.threshold,
                body_coverage=full_coverage[0], score=float(scores[index, best]),
                reason='Не видны глаза или плечи' if full_coverage[0] < .6 else None,
                inference_ms=round((time.perf_counter()-started)*1000,1),
                score_kind='similarity',
                candidates=[dict(word=model.labels[j] if j else 'Другой жест',
                                 score=float(scores[index, j])) for j in ranking])
