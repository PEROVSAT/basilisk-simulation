"""Render the machine-readable results; no inferred PASS for missing runs."""
import json
from pathlib import Path


def generate(directory):
    directory = Path(directory)
    results = json.loads((directory/'results.json').read_text())
    rows = ['# Magnetic validation execution results', '',
            'Numerical verification does not validate material properties.', '',
            '| Check | Status | Details |', '| --- | --- | --- |']
    for item in results['checks']:
        rows.append(f"| {item['name']} | {item['status']} | {json.dumps(item['details'])} |")
    rows += ['', '## Provenance', '', '```json', json.dumps(results['provenance'], indent=2), '```', '']
    (directory/'report.md').write_text('\n'.join(rows), encoding='utf-8')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('directory')
    generate(parser.parse_args().directory)
