"""Пересобрать КТ1 по утверждённой обложке, тексту отчёта и записанному эксперименту."""
import json
from pathlib import Path
from copy import deepcopy
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

base = Path(__file__).resolve().parent
d = Document(base / 'docs' / 'КТ1_шаблон.docx')
report = json.loads((base / 'gestures/model/report.json').read_text(encoding='utf-8'))
sections = json.loads((base / 'docs/report_sections.json').read_text(encoding='utf-8-sig'))
motion = json.loads((base / 'gestures/motion_trial/evaluation.json').read_text(encoding='utf-8'))
assert len(motion['test_ids']) == 255 and motion['test_ids'] == report['test_ids']
competitors, results = d.tables
body = d._element.body
for table in (competitors, results):
    body.remove(table._tbl)


def layout(table, widths):
    table.autofit = False
    for col, width in zip(table.columns, widths):
        col.width = Cm(width)
        for cell in col.cells:
            cell.width = Cm(width)
    for i, row in enumerate(table.rows):
        props = row._tr.get_or_add_trPr()
        props.append(OxmlElement('w:cantSplit'))
        if i == 0:
            props.append(OxmlElement('w:tblHeader'))
        for cell in row.cells:
            for p in cell.paragraphs:
                p.paragraph_format.first_line_indent = Cm(0)
                p.paragraph_format.space_before = Pt(2)
                p.paragraph_format.space_after = Pt(3)
                p.paragraph_format.keep_with_next = i == 0


def vocabulary():
    groups = [
        ('Общение', 'да, я, ты, мы, хорошо'),
        ('Люди и семья', 'друг, семья, мать, отец'),
        ('Действия и желания', 'знать, хотеть, пить, есть, работать'),
        ('Быт и учёба', 'дом, школа, книга, вода'),
        ('Время', 'сегодня, время'),
    ]
    assert sorted(w for _, words in groups for w in words.split(', ')) == sorted(report['labels'][1:])
    table = d.add_table(rows=0, cols=2)
    table.style = 'Table Grid'
    for i, values in enumerate([('Тема', 'Слова в разметке Slovo')] + groups):
        for cell, value in zip(table.add_row().cells, values):
            r = cell.paragraphs[0].add_run(value)
            r.bold = i == 0
            r.font.size = Pt(11)
            if i == 0:
                fill = OxmlElement('w:shd')
                fill.set(qn('w:fill'), 'E8EEF5')
                cell._tc.get_or_add_tcPr().append(fill)
    layout(table, [5.4, 11.6])


def scores():
    results.add_column(Cm(3.4))
    results._tbl.append(deepcopy(results.rows[-1]._tr))
    rows = [('Модель и обучение', 'Верно из 255', 'Доля верных', 'Macro-F1')]
    for key, name in [('baseline', 'Conv1D, 207 записей'), ('train207', 'KRR, 207 записей'),
                      ('refit293', 'KRR, 293 записи')]:
        m = motion[key]
        hits = sum(row[i] for i, row in enumerate(m['confusion_matrix']))
        assert abs(hits / len(motion['test_ids']) - m['accuracy']) < 1e-6
        rows.append((name, str(hits), f"{m['accuracy']*100:.1f} %".replace('.', ','),
                     f"{m['macro_f1']:.3f}".replace('.', ',')))
    assert len(results.rows) == len(rows)
    for idx, (row, labels) in enumerate(zip(results.rows, rows)):
        for i, (cell, value) in enumerate(zip(row.cells, labels)):
            p = cell.paragraphs[0]
            p.clear()
            r = p.add_run(value)
            r.bold = idx == 0
            r.font.size = Pt(11.5)
            if idx == 0:
                fill = OxmlElement('w:shd')
                fill.set(qn('w:fill'), 'E8EEF5')
                cell._tc.get_or_add_tcPr().append(fill)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if i else WD_ALIGN_PARAGRAPH.LEFT
    body.insert(len(body)-1, results._tbl)
    layout(results, [6.1, 3.8, 3.7, 3.4])


for index, section in enumerate(sections):
    h = d.add_heading(section['title'], 1)
    h.paragraph_format.page_break_before = bool(index)
    h.paragraph_format.space_before = Pt(0)
    after_table = False
    for block in section['paragraphs']:
        if isinstance(block, str):
            p = d.add_paragraph(block)
            if after_table:
                p.paragraph_format.space_before = Pt(6)
        elif 'heading' in block:
            h = d.add_heading(block['heading'], 1)
            h.paragraph_format.space_before = Pt(10)
        elif 'subtitle' in block:
            h = d.add_heading(block['subtitle'], 2)
            h.paragraph_format.space_before = Pt(5)
            h.paragraph_format.space_after = Pt(5)
            h.paragraph_format.keep_with_next = True
            for r in h.runs:
                r.font.size = Pt(12)
                r.bold = True
                r.italic = False
                r.font.color.rgb = RGBColor(0, 0, 0)
        elif 'source' in block:
            from docx.opc.constants import RELATIONSHIP_TYPE as RT
            label, url = block['source'].rsplit(' ', 1)
            p = d.add_paragraph(label + ' ')
            link = OxmlElement('w:hyperlink')
            link.set(qn('r:id'), p.part.relate_to(url, RT.HYPERLINK, is_external=True))
            target = p.add_run(url)
            target.font.size = Pt(11)
            target.font.color.rgb = RGBColor(25, 68, 109)
            target.underline = True
            link.append(target._r)
            p._p.append(link)
            p.paragraph_format.first_line_indent = Cm(0)
            p.paragraph_format.space_after = Pt(4)
            p.paragraph_format.keep_together = True
            for r in p.runs:
                r.font.size = Pt(11)
        elif 'competitors_table' in block:
            body.insert(len(body)-1, competitors._tbl)
            layout(competitors, [4.1, 5.0, 7.9])
        elif 'words_table' in block:
            vocabulary()
        elif 'metrics_table' in block:
            scores()
        after_table = isinstance(block, dict) and any(k.endswith('_table') for k in block)

d.save(base / 'КТ1_обновлено.docx')

