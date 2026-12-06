"""Скачивает по одному обучающему примеру на класс вместе с копиями исходных лицензий."""
import json
import zipfile
from pathlib import Path
from urllib.request import urlopen

from .prepare_slovo import WORDS
from .slovo_data import CACHE, RemoteZip
from .train_slovo import split_samples


ATTRIBUTION = (
    'Набор данных Slovo: русский жестовый язык. '
    'Авторы: Александр Капитанов, Карина Кванчиани, Александр Нагаев, Елизавета Петрова. '
    'ICVS 2023. https://github.com/hukenovs/slovo\n'
    'Источник: официальные файлы slovo.zip и slovo_mediapipe.json. '
    'Копии лицензий: license_en_us.pdf и license_ru.pdf. '
    'Это учебные примеры, а не независимая проверка качества.\n'
)


def main():
    samples = [json.loads(line) for line in (CACHE / 'selected.jsonl').open(encoding='utf-8')]
    splits, _ = split_samples(samples)

    destination = Path(__file__).resolve().parents[1] / 'static/slovo_examples'
    destination.mkdir(exist_ok=True)
    items = []

    with zipfile.ZipFile(RemoteZip()) as archive:
        names = {Path(name).stem: name for name in archive.namelist() if name.endswith('.mp4')}
        for index, word in enumerate(WORDS):
            sample = next(item for item in splits['train'] if item['label'] == word)
            filename = f'{index:02}.mp4'
            path = destination / filename
            if not path.exists():
                path.write_bytes(archive.read(names[sample['id']]))
                print(word, path.stat().st_size, flush=True)
            items.append({
                'word': word,
                'url': '/static/slovo_examples/' + filename,
                'sample_id': sample['id'],
                'split': 'учебный пример, не независимая проверка',
            })

    (destination / 'index.json').write_text(
        json.dumps(items, ensure_ascii=False, indent=2), encoding='utf-8'
    )

    for language in ('en_us', 'ru'):
        path = destination / f'license_{language}.pdf'
        if not path.exists():
            url = f'https://raw.githubusercontent.com/hukenovs/slovo/main/license/{language}.pdf'
            with urlopen(url, timeout=30) as response:
                path.write_bytes(response.read())

    (destination / 'ATTRIBUTION.txt').write_text(ATTRIBUTION, encoding='utf-8')


if __name__ == '__main__':
    main()
