"""Validate proposed schemas and synthetic examples. Does not test AXX runtime."""
from pathlib import Path
import json
import csv
from copy import deepcopy
try:
    from jsonschema import Draft202012Validator, FormatChecker
except ImportError as exc:
    raise SystemExit('Install jsonschema in a separate approved Python environment.') from exc
ROOT = Path(__file__).resolve().parent

def main() -> None:
    schemas = sorted((ROOT / 'contracts').glob('*.schema.json'))
    if not schemas:
        raise SystemExit('No schemas found')
    for path in schemas:
        schema = json.loads(path.read_text(encoding='utf-8'))
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        name = path.name.removesuffix('.schema.json')
        example = json.loads((ROOT / 'fixtures' / f'{name}.example.json').read_text(encoding='utf-8'))
        validator.validate(example)
        for bad in (dict(example, unauthorized=True), dict(example, schema_version='999')):
            if validator.is_valid(bad):
                raise ValueError(f'{name}: accepted negative fixture')
        bad = deepcopy(example)
        memory_key = 'memory' if 'memory' in example else 'memory_scope'
        del bad[memory_key]
        if validator.is_valid(bad):
            raise ValueError(f'{name}: accepted missing memory')
        print(f'PASS {name} (1 positive, 3 negative)')
    with (ROOT / 'MATRIZ-ACEPTACION.csv').open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    if not rows or len({r['id'] for r in rows}) != len(rows):
        raise ValueError('Empty matrix or duplicate IDs')
    if {r['gate'] for r in rows} != {f'G{i}' for i in range(13)}:
        raise ValueError('Missing gate')
    print(f'PASS matrix: {len(rows)} unique cases, 13 gates')
    print('Specification validation only; no runtime/native acceptance.')

if __name__ == '__main__':
    main()
