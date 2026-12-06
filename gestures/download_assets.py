"""Скачивает зафиксированные ресурсы библиотеки отслеживания для локальной и офлайн-работы."""
from pathlib import Path
from urllib.request import urlopen

BASE=Path(__file__).resolve().parents[1]/'static/vendor/mediapipe'
ASSETS={
 'vision_bundle.mjs':'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.21/vision_bundle.mjs',
 'wasm/vision_wasm_internal.js':'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.21/wasm/vision_wasm_internal.js',
 'wasm/vision_wasm_internal.wasm':'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.21/wasm/vision_wasm_internal.wasm',
 'wasm/vision_wasm_nosimd_internal.js':'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.21/wasm/vision_wasm_nosimd_internal.js',
 'wasm/vision_wasm_nosimd_internal.wasm':'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.21/wasm/vision_wasm_nosimd_internal.wasm',
 'hand_landmarker.task':'https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task',
 'pose_landmarker_lite.task':'https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task',
 'LICENSE':'https://raw.githubusercontent.com/google-ai-edge/mediapipe/master/LICENSE',
}
if __name__=='__main__':
    for name,url in ASSETS.items():
        path=BASE/name
        if path.exists() and path.stat().st_size>100: continue
        path.parent.mkdir(parents=True,exist_ok=True)
        with urlopen(url,timeout=90) as response: data=response.read()
        if len(data)<100: raise RuntimeError(f'Некорректный ресурс {name}')
        temporary=path.with_suffix(path.suffix+'.tmp');temporary.write_bytes(data);temporary.replace(path)
        print(f'{name}: {len(data)} bytes',flush=True)
