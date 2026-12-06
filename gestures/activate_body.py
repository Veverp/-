"""Активирует проверенную модель с позой, сохраняя прежние веса как базовую версию."""
import json
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    current = (root / 'gestures/model').resolve()
    previous = (root / 'gestures/model_hand_only').resolve()
    candidate = (root / 'gestures/model_body').resolve()

    for path in (current, previous, candidate):
        if path.parent != (root / 'gestures').resolve():
            raise ValueError('Недопустимый путь к модели')

    metadata = json.loads((candidate / 'metadata.json').read_text(encoding='utf-8'))
    report = json.loads((candidate / 'report.json').read_text(encoding='utf-8'))
    if metadata.get('schema') != 3 or metadata.get('features') != 235:
        raise ValueError('Неподходящий формат модели с позой')
    if previous.exists():
        raise ValueError('Резервная копия уже есть, сохраните её перед активацией')

    attribution = (current / 'ATTRIBUTION.txt').read_text(encoding='utf-8')
    addition = (
        'Версия с координатами относительно тела: начало в середине глаз, '
        'масштаб по ширине плеч. Исходные ролики Slovo заново обработаны '
        'через MediaPipe для рук и позы. Сравнение и ограничения — в report.json.\n'
    )
    (candidate / 'ATTRIBUTION.txt').write_text(attribution + addition, encoding='utf-8')

    current.rename(previous)
    try:
        candidate.rename(current)
    except Exception:
        previous.rename(current)
        raise

    index = json.loads((root / 'static/slovo_examples/index.json').read_text(encoding='utf-8'))
    references = []
    for item in index:
        path = root / 'gestures/slovo_cache/body_points' / f"{item['sample_id']}.json"
        references.append(json.loads(path.read_text(encoding='utf-8')))

    points = {
        'source': 'Учебные примеры Slovo: руки и поза, не независимая проверка',
        'samples': references,
    }
    (root / 'static/slovo_examples/points.json').write_text(
        json.dumps(points, ensure_ascii=False), encoding='utf-8'
    )

    keys = ['accuracy', 'macro_f1', 'accepted_accuracy', 'accepted_fraction', 'counts', 'threshold']
    print(json.dumps({key: report[key] for key in keys}, ensure_ascii=False, indent=2))
    baseline = report['paired_baseline']
    print('Парное сравнение:', baseline['accuracy'], baseline['macro_f1'])


if __name__ == '__main__':
    main()
