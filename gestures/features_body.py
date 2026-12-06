"""2D-координаты с началом между глазами и масштабом по плечам; несвязанные оси z не смешиваем."""
import numpy as np
SCHEMA=3
FEATURE_VERSION=3
STEPS=32
FEATURES=235
POSE_INDICES=[0,2,5,7,8,9,10,11,12,13,14]

def prepare(sample):
    if sample.get('schema')!=SCHEMA:raise ValueError('Нужны новые записи рук и корпуса, schema=3')
    frames=np.asarray(sample.get('frames'),dtype=np.float32)
    times=np.asarray(sample.get('times'),dtype=np.float32)
    aspect=float(sample.get('aspect',0))
    if not .25<=aspect<=4:raise ValueError('Неверное соотношение сторон камеры')
    if frames.ndim!=2 or frames.shape[1]!=260 or not 10<=len(frames)<=240:raise ValueError('Нужно 10–240 кадров по 260 значений')
    if not np.isfinite(frames).all() or np.max(np.abs(frames))>10:raise ValueError('Некорректные точки')
    if times.shape!=(len(frames),) or not np.isfinite(times).all() or np.any(np.diff(times)<=0):raise ValueError('Неверные временные метки')
    if not .5<=times[-1]-times[0]<=10:raise ValueError('Запись должна длиться 0,5–10 секунд')
    if float(np.max(np.diff(times))) > 1.0:raise ValueError('Слишком большой разрыв между кадрами')
    masks=frames[:,126:128]
    if not np.isin(masks,[0,1]).all():raise ValueError('Неверные маски кистей')
    pose=frames[:,128:].reshape(-1,33,4)
    xy=pose[:,:,:2].copy();xy[:,:,0]*=aspect
    origin=(xy[:,2]+xy[:,5])/2
    shoulder=xy[:,12]-xy[:,11]
    scale=np.linalg.norm(shoulder,axis=1)
    valid=(pose[:,[2,5,11,12],3].min(axis=1)>=.4)&(scale>=.08)
    scale=np.maximum(scale,.08)
    axis_x=shoulder/scale[:,None]
    # Держим вертикальную ось направленной вниз на изображении независимо от ведущей руки.
    axis_x=np.where((axis_x[:,0]<0)[:,None],-axis_x,axis_x)
    axis_y=np.stack([-axis_x[:,1],axis_x[:,0]],axis=1)
    def rotate(value):
        return np.stack([(value*axis_x[:,None,:]).sum(axis=2),(value*axis_y[:,None,:]).sum(axis=2)],axis=2)
    columns=[]
    for hand in range(2):
        points=frames[:,hand*63:(hand+1)*63].reshape(-1,21,3).copy()
        points[:,:,0]*=aspect;points[:,:,2]*=aspect
        wrist=points[:,0,:]
        palm=np.maximum(np.linalg.norm(points[:,9,:2]-wrist[:,:2],axis=1),.015)
        relative=points-wrist[:,None,:]
        local=np.concatenate([rotate(relative[:,:,:2]),relative[:,:,2:]],axis=2)/palm[:,None,None]
        body=rotate(points[:,:,:2]-origin[:,None,:])/scale[:,None,None]
        present=(masks[:,hand]*valid)[:,None]
        columns.extend([np.clip(local,-10,10).reshape(-1,63)*present,np.clip(body,-10,10).reshape(-1,42)*present])
    effective_masks=masks*valid[:,None]
    pose_relative=rotate(xy[:,POSE_INDICES]-origin[:,None,:])/scale[:,None,None]
    pose_relative*=((pose[:,POSE_INDICES,3]>=.4)&valid[:,None])[:,:,None]
    columns.extend([effective_masks,np.clip(pose_relative,-10,10).reshape(-1,22),valid[:,None]])
    features=np.concatenate(columns,axis=1).astype(np.float32)
    indices=np.abs(times[:,None]-np.linspace(times[0],times[-1],STEPS)[None,:]).argmin(axis=0)
    return features[indices]

def coverage(sample):
    prepared=prepare(sample)
    return float(prepared[:,-1].mean()),float((prepared[:,210:212].sum(axis=1)>0).mean())
