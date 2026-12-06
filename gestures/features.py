"""Общая версионированная предобработка для обучения и работы сервиса."""
import numpy as np

SCHEMA = 1
STEPS = 32
FEATURES = 134
FEATURE_VERSION = 2

def prepare(sample):
    if sample.get('schema') != SCHEMA:
        raise ValueError('Неподдерживаемая версия записи')
    frames = np.asarray(sample.get('frames'), dtype=np.float32)
    times = np.asarray(sample.get('times'), dtype=np.float32)
    if frames.ndim != 2 or frames.shape[1] != 128 or not 10 <= len(frames) <= 240:
        raise ValueError('Нужно от 10 до 240 кадров по 128 координат')
    if times.shape != (len(frames),) or not np.isfinite(times).all() or np.any(np.diff(times) <= 0):
        raise ValueError('Временные метки должны строго возрастать')
    if not 0.5 <= float(times[-1] - times[0]) <= 10:
        raise ValueError('Длительность записи должна быть от 0,5 до 10 секунд')
    if float(np.max(np.diff(times))) > 1.0:
        raise ValueError('Слишком большой разрыв между кадрами')
    if not np.isfinite(frames).all() or np.max(np.abs(frames)) > 5:
        raise ValueError('Некорректные координаты')
    masks = frames[:,126:]
    if not np.isin(masks,[0,1]).all():
        raise ValueError('Маски рук должны быть 0 или 1')
    # В старом наборе руки пронумерованы, а не разделены по анатомии. Приводим
    # оба источника к одному порядку по горизонтали; отсутствующие руки идут в конец.
    frames=frames.copy()
    swap=(masks[:,0]==0)&(masks[:,1]==1) | ((masks[:,0]==1)&(masks[:,1]==1)&(frames[:,0]>frames[:,63]))
    frames[swap,:126]=frames[swap,:126].reshape(-1,2,63)[:,::-1,:].reshape(-1,126)
    frames[swap,126:]=frames[swap,126:][:,::-1]
    masks=frames[:,126:]
    # 63 локальные координаты + 3 абсолютные координаты запястья для каждой руки.
    # Сохраняем положение запястья и геометрию между руками, а не выбрасываем их.
    columns = []
    for hand in range(2):
        xyz = frames[:,hand*63:(hand+1)*63].reshape(-1,21,3)
        wrist = xyz[:,0,:]
        scale = np.linalg.norm(xyz[:,9,:2] - wrist[:,:2],axis=1)
        scale = np.maximum(scale,0.02)
        local = np.clip((xyz-wrist[:,None,:])/scale[:,None,None],-10,10)
        present = masks[:,hand,None]
        columns.extend([local.reshape(-1,63)*present,wrist*present])
    columns.append(masks)
    features = np.concatenate(columns,axis=1)
    # Пересэмплирование по ближайшему кадру сохраняет согласованность масок и поз.
    target = np.linspace(times[0],times[-1],STEPS)
    indices = np.abs(times[:,None]-target[None,:]).argmin(axis=0)
    return features[indices].astype(np.float32)

def hand_coverage(sample):
    return float((np.asarray(sample['frames'])[:,126:128].sum(axis=1)>0).mean())
