"""Claude's own checks of SENTINEL's defects D1-D6 against FORJA's corrected engine (run with the folder as argument)."""
import sys, math
sys.path.insert(0, sys.argv[1])
from engine import evaluate, CalcError
cases = [
    ('D1 anidamiento profundo', lambda: evaluate('(' * 5000 + '1' + ')' * 5000)),
    ('D2 potencia compleja', lambda: evaluate('(-8)^(1/3)')),
    ('D3 tipo no texto', lambda: evaluate(123)),
    ('D3 desbordamiento', lambda: evaluate('10^10^10')),
    ('D4 dígito unicode', lambda: evaluate('٣+1')),
    ('D5 literal infinito', lambda: evaluate('1' + '0' * 400)),
    ('D6 variable nan', lambda: evaluate('x+1', {'x': float('nan')})),
]
bad = 0
for name, f in cases:
    try:
        r = f(); ok = False; out = f'devolvió {r!r}'
    except CalcError as e:
        ok, out = True, f'CalcError: {str(e)[:70]}'
    except BaseException as e:
        ok, out = False, f'{type(e).__name__}: {str(e)[:70]}'
    bad += not ok
    print('OK ' if ok else 'MAL', name, '->', out)
print(f'defectos: {len(cases) - bad} resueltos, {bad} abiertos')
