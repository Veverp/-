"""Activate the verified body model, keeping the previous weights as a baseline."""
import json
from pathlib import Path

def main():
    root=Path(__file__).resolve().parents[1]
    current=(root/'gestures/model').resolve()
    previous=(root/'gestures/model_hand_only').resolve()
    candidate=(root/'gestures/model_body').resolve()
    for path in (current,previous,candidate):
        if path.parent!=(root/'gestures').resolve():raise ValueError('Unsafe model path')
    metadata=json.loads((candidate/'metadata.json').read_text(encoding='utf-8'))
    report=json.loads((candidate/'report.json').read_text(encoding='utf-8'))
    if metadata.get('schema')!=3 or metadata.get('features')!=235:raise ValueError('Wrong body model format')
    if previous.exists():raise ValueError('Baseline backup already exists; preserve it before activation')
    attribution=(current/'ATTRIBUTION.txt').read_text(encoding='utf-8')
    (candidate/'ATTRIBUTION.txt').write_text(attribution+'Body-relative version: eyes midpoint, shoulders scale; raw Slovo videos re-extracted with MediaPipe hands+pose. See report.json for independent comparison.\n',encoding='utf-8')
    current.rename(previous)
    try:candidate.rename(current)
    except Exception:
        previous.rename(current);raise
    index=json.loads((root/'static/slovo_examples/index.json').read_text(encoding='utf-8'))
    references=[json.loads((root/'gestures/slovo_cache/body_points'/f"{item['sample_id']}.json").read_text(encoding='utf-8')) for item in index]
    (root/'static/slovo_examples/points.json').write_text(json.dumps({'source':'Slovo training references, hands+pose; not independent evaluation','samples':references},ensure_ascii=False),encoding='utf-8')
    print(json.dumps({key:report[key] for key in ['accuracy','macro_f1','accepted_accuracy','accepted_fraction','counts','threshold']},ensure_ascii=False,indent=2))
    print('Paired baseline:',report['paired_baseline']['accuracy'],report['paired_baseline']['macro_f1'])

if __name__=='__main__':main()
