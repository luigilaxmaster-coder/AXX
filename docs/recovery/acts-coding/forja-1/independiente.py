import sys; sys.path.insert(0, sys.argv[1]); from engine import evaluate, CalcError
ok = bad = 0
def eq(expr, want, v=None):
    global ok, bad
    got = evaluate(expr, v)
    if abs(got - want) < 1e-9: ok += 1
    else: bad += 1; print('FAIL', expr, got, '!=', want)
def err(expr, pos, v=None):
    global ok, bad
    try: evaluate(expr, v); bad += 1; print('FAIL no error', expr)
    except CalcError as e:
        if e.position == pos: ok += 1
        else: bad += 1; print('FAIL pos', expr, e.position, '!=', pos)
eq('2^3^2', 512); eq('(2^3)^2', 64); eq('1 + 2 * 3', 7); eq('-(3)', -3); eq('--4', 4); eq('10 / 4', 2.5)
eq('max(1, 7, 3) + min(4, -2)', 5); eq('sqrt(16) + abs(-3)', 7); eq('x * y + 1', 13, {'x': 3, 'y': 4}); eq('2 * (3 + 4) ^ 2', 98)
err('1 / 0', 2); err('2 + zz', 4); err('(1 + 2', 0); err('3 $ 4', 2)
print(f'independiente: {ok} ok, {bad} fallos')
