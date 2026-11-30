"""Read-only source extraction; retains Excel row identifiers for provenance."""
from pathlib import Path
import json
import pandas as pd
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parent


def extract():
    output = ROOT/'output'
    output.mkdir(exist_ok=True)
    path = output/'telemetry_extracted.csv'
    workbook = load_workbook(ROOT/'source/telemetry.xlsx', read_only=True, data_only=True)
    sheet = workbook['Hoja1']
    rows = sheet.iter_rows(values_only=True)
    header = next(rows)
    frame = pd.DataFrame(rows, columns=header)
    frame.insert(0, 'source_row', range(2, len(frame)+2))
    workbook.close()
    frame.to_csv(path, index=False)
    workbook = load_workbook(ROOT/'source/variable_description.xlsx', read_only=True, data_only=True)
    dictionary = []
    for i, row in enumerate(workbook.worksheets[0].iter_rows(max_col=4, values_only=True), 1):
        if i > 1 and row[0] is not None:
            dictionary.append(dict(source_row=i, variable=row[0], units=row[1], description=row[2], notes=row[3]))
    workbook.close()
    (output/'variable_dictionary.json').write_text(json.dumps(dictionary, indent=2, ensure_ascii=False), encoding='utf-8')
    print('Extracted', len(frame), 'rows,', len(header), 'columns', flush=True)


if __name__ == '__main__':
    extract()
