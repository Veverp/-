"""Локальный список слов только на добавление. Добавление названия не обучает жест."""
import hashlib
import json
import os
import tempfile
import threading
import unicodedata
from pathlib import Path

BASE = Path(__file__).parent / 'vocabulary.json'
CUSTOM = Path(os.environ.get('GESTURE_WORDS_FILE',Path(__file__).parent / 'custom_vocabulary.json'))
_lock = threading.Lock()

def key(word):
    return ' '.join(unicodedata.normalize('NFKC',word).split()).casefold().replace('ё','е')

def load_vocabulary():
    base=json.loads(BASE.read_text(encoding='utf-8'))
    custom=json.loads(CUSTOM.read_text(encoding='utf-8')) if CUSTOM.exists() else []
    return base+custom

def append_words(words):
    if not isinstance(words,list) or not words or len(words)>500:
        raise ValueError('Нужен список от 1 до 500 слов')
    cleaned=[]
    for word in words:
        if not isinstance(word,str): raise ValueError('Каждый элемент должен быть строкой')
        word=' '.join(unicodedata.normalize('NFKC',word).split())
        if not word or len(word)>80 or '\ufffd' in word or any(unicodedata.category(c).startswith('C') for c in word):
            raise ValueError('Слово должно содержать от 1 до 80 символов без управляющих знаков')
        cleaned.append(word)
    with _lock:
        current=load_vocabulary(); known={key(v['word']) for v in current}
        custom=current[len(json.loads(BASE.read_text(encoding='utf-8'))):]
        added=[]
        for word in cleaned:
            normalized=key(word)
            if normalized in known: continue
            label='custom_'+hashlib.sha256(normalized.encode('utf-8')).hexdigest()[:20]
            item={'id':label,'word':word}
            added.append(item);known.add(normalized)
        if len(current)+len(added)>1000: raise ValueError('В словаре может быть не более 1000 классов')
        if added:
            CUSTOM.parent.mkdir(parents=True,exist_ok=True)
            handle,name=tempfile.mkstemp(prefix='vocabulary-',suffix='.tmp',dir=CUSTOM.parent)
            try:
                with os.fdopen(handle,'w',encoding='utf-8') as file:
                    json.dump(custom+added,file,ensure_ascii=False,indent=2)
                os.replace(name,CUSTOM)
            finally:
                if os.path.exists(name): os.unlink(name)
        return {'added':added,'skipped':len(words)-len(added),'vocabulary':current+added}
