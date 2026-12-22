# Revisión final independiente · calc/engine.py (r2-revision-final)

Act: SENTINEL · alcance: cierre de la revisión de seguridad sin repetir la auditoría completa.
Entradas: `calc/engine.py`, `calc/test_engine.py`, `calc/revision.md`, `calc/plan_correccion.md`,
`calc/_r1_test_out.txt`, `calc/cierre.md`.

---

## 1. Comandos ejecutados

| # | Comando | Resultado |
|---|---|---|
| 1 | `run_python {"path":"calc/test_engine.py"}` | `ok: true`, stdout `\nRan 54 tests, 0 failures\n`, stderr vacío |
| 2 | `run_python {"path":"calc/_sentinel_r2_probe.py"}` | Sondeo dirigido D1-D6 + entradas vacías (salida en `calc/_sentinel_r2_probe_out.txt`) |
| 3 | `run_python {"path":"calc/_sentinel_r2_anchors.py"}` | Grep por anclas de línea de D1-D6 en `engine.py` |
| 4 | `run_python {"path":"calc/_sentinel_r2_files.py"}` | Existencia/tamaño de los entregables +二分 de profundidad máxima + literales exponenciales |

Todos los sondeos se ejecutaron dentro del espacio de trabajo, con la biblioteca estándar y sin red.

---

## 2. Salida literal de la suite (paso 1)

Comando: `run_python {"path":"calc/test_engine.py"}`

```
{
  "ok": true,
  "stdout": "\nRan 54 tests, 0 failures\n",
  "stderr": ""
}
```

Verificación del requisito: la salida declara **54 pruebas y 0 fallos** (`Ran 54 tests, 0 failures`),
con error estándar vacío. Coincide literalmente con `calc/_r1_test_out.txt`.

Nota sobre el recuento: `calc/test_engine.py` contiene 48 pruebas preexistentes + 6 de regresión
D1-D6 (`test_regression_d1_recursion`, `d2_no_complex`, `d3_bad_types`, `d4_unicode_digits`,
`d5_huge_numbers`, `d6_nan_inf_vars`) = 54 funciones `test_*`, todas descubiertas por el runner
propio (`sorted(globals())`), que es el que se ejecutó. No hay tests omitidos ni ignorados.

---

## 3. Comprobación dirigida D1-D6 en `calc/engine.py`

Verificación por lectura dirigida y por anclas de línea (grep sobre el fichero real).

### D1 · Límite de profundidad (RecursionError controlado) — CORREGIDO

Anclas encontradas:

```
L181: MAX_DEPTH = 60
L188: self.depth = 0
L191: if self.depth > MAX_DEPTH:
L214/L225: self.depth += 1 / -= 1   (_parse_expr)
L228/L239: self.depth += 1 / -= 1   (_parse_term)
L242/L252: self.depth += 1 / -= 1   (_parse_unary)
L264/L300: self.depth += 1 / -= 1   (_parse_primary)
```

Además, `evaluate` envuelve `parser.parse()` + `_eval(...)` en `except RecursionError:` y lo traduce a
`CalcError("expresión demasiado profunda", 0) from None` (cola del fichero, tras `vars_dict[key] = converted`).

Prueba real (sonda):

```
D1 chain993:  CalcError -> expresión demasiado profunda at position 0
D1 parens197: CalcError -> expresión demasiado profunda at position 15
D1 unary984:  CalcError -> expresión demasiado profunda at position 58
D1 chain5000: CalcError -> expresión demasiado profunda at position 0
D1 chain50 (control): OK -> 50.0 (type=float)
```

Ningún `RecursionError` escapa. **Conforme.**

### D2 · Rechazo de complejos en `^` — CORREGIDO

En la rama `^` de `_eval`:

```
result = left ** right
if isinstance(result, complex):
    raise CalcError("resultado complejo no permitido", node.position)
```

Prueba real:

```
D2 (-8)^(1/3): CalcError -> resultado complejo no permitido at position 4
D2 4^(1/2):    OK -> 2.0 (type=float)
```

El contrato `-> float` se mantiene y el caso legítimo sigue funcionando. **Conforme.**

### D3 · Tipos de entrada inválidos — CORREGIDO

En `evaluate`:

```
if not isinstance(text, str): raise CalcError("expresión no textual", 0)
if variables is not None and not isinstance(variables, dict): raise CalcError("mapa de variables inválido", 0)
... if not isinstance(key, str): raise CalcError("nombre de variable inválido", 0)
... except (TypeError, ValueError, OverflowError) as exc: raise CalcError(...)
```

Prueba real (los 8 casos de `revision.md` D3):

```
text=123        -> CalcError: expresión no textual at position 0
text=None      -> CalcError: expresión no textual at position 0
text=b'1+1'    -> CalcError: expresión no textual at position 0
text=['1']     -> CalcError: expresión no textual at position 0
vars=[]        -> CalcError: mapa de variables inválido at position 0
vars='x'       -> CalcError: mapa de variables inválido at position 0
vars=5         -> CalcError: mapa de variables inválido at position 0
vars={'x': 10**400} -> CalcError: valor de variable inválido: int too large to convert to float at position 0
vars={1: 2}    -> CalcError: nombre de variable inválido at position 0
```

No escapan `AttributeError` ni `OverflowError`. **Conforme.**

### D4 · Dígitos Unicode / léxico ASCII estricto — CORREGIDO

Anclas: `_read_number` usa `self.text[i] in "0123456789"`; `next_token` usa `ch in "0123456789"`
para dígitos y `ch.isascii() and (ch.isalpha() or ch == "_")` para identificadores. No queda
ningún `isdigit()`/`isalpha()` sin guarda ASCII.

Prueba real:

```
D4 superscript2 ('²'):  CalcError -> carácter inválido at position 0
D4 arabic-indic ('١٢'):  CalcError -> carácter inválido at position 0
D4 '1²':                CalcError -> carácter inválido at position 1
D4 ident acentuado:     CalcError -> carácter inválido at position 0
```

**Conforme.**

### D5 · Números enormes / resultados no finitos — CORREGIDO

Anclas: `_read_number` valida `math.isfinite(value)` tras `float(...)` -> `CalcError("número fuera de rango", start)`;
las operaciones binarias de `_eval` validan `math.isfinite(result)` y capturan `OverflowError` ->
`CalcError("resultado fuera de rango", node.position)`.

Prueba real:

```
D5 '9'*400:            CalcError -> número fuera de rango at position 0
D5 x*x con x=1e308:   CalcError -> resultado fuera de rango at position 2
D5 2^1024:            CalcError -> resultado fuera de rango at position 2
D5 1/0:               CalcError -> división entre cero at position 2
```

No se devuelve `inf`/`nan` en silencio. **Conforme.**

### D6 · Variables `nan`/`inf` — CORREGIDO

Tras `float(value)` en `evaluate` se comprueba la finitud del valor convertido; los no finitos se
rechazan con `CalcError("valor de variable inválido", 0)`.

Prueba real:

```
D6 nan var:        CalcError -> valor de variable inválido at position 0
D6 inf var:        CalcError -> valor de variable inválido at position 0
D6 'nan' (str):    CalcError -> valor de variable inválido at position 0
D6 'inf' (str):    CalcError -> valor de variable inválido at position 0
```

**Conforme.**

### Entradas vacías y casos límite adicionales — CONFORME

```
''            -> CalcError: expresión vacía at position 0
'   '         -> CalcError: expresión vacía at position 0
tab/newline  -> CalcError: expresión vacía at position 0
'x'          -> CalcError: variable desconocida at position 0
'foo(1)'     -> CalcError: función desconocida at position 0
'sqrt(-1)'   -> CalcError: error de evaluación: math domain error at position 0
'min()'      -> CalcError: número de argumentos incorrecto at position 0
'abs(1,2)'   -> CalcError: número de argumentos incorrecto at position 0
'(1 + 2'     -> CalcError: paréntesis sin cerrar at position 0
'1 + )'      -> CalcError: paréntesis de cierre sobrante at position 4
'1 + $'      -> CalcError: carácter inválido at position 4
'1 +'        -> CalcError: falta operando at position 3
'min(1,)'    -> CalcError: falta operando at position 6
```

Controles de correctitud (sin regresión): `2+3*4` -> 14.0 · `2^3^2` -> 512.0 · `-2^2` -> -4.0 ·
`2^-3` -> 0.125 · `.5*4` -> 2.0 · `5.` -> 5.0 · `max(a,b,c)` -> 9.0. Todos `float`.

### Ausencia de `eval`/`exec` — CONFORME

Barrido de todas las líneas de `engine.py` que contienen `eval`, `exec`, `compile`, `__import__`,
`import `, `subprocess`, `pickle` u `open(`:

```
L1  (docstring): """Safe arithmetic expression evaluator.
L3  (docstring): No eval/exec/compile/ast.literal_eval; only the Python standard library.
L6  from __future__ import annotations
L8  import math
L9  from dataclasses import dataclass, field
L10 from typing import Any
L322 def _eval(node: Node, variables: dict[str, float]) -> float:
L333 val = _eval(node.operand, variables)
L339 left = _eval(node.left, variables)
L340 right = _eval(node.right, variables)
L367 raise CalcError(f"error de evaluación: {exc}", node.position)
L381 values = [_eval(arg, variables) for arg in node.args]
L385 raise CalcError(f"error de evaluación: {exc}", node.position)
L397 raise CalcError(f"error de evaluación: {exc}", node.position)
L410 def evaluate(...)
```

Los únicos imports son `math`, `dataclasses` y `typing` (más `__future__`). No hay `eval`/`exec`/`compile`/
`ast.literal_eval`/`__import__`/`subprocess`/`pickle`/`open(` en el fichero: las coincidencias son el
nombre interno `_eval` (función recursiva propia), la docstring y el nombre público `evaluate`.
**Conforme.**

---

## 4. Comprobación de `calc/cierre.md`

Entregables declarados en `cierre.md` frente a su existencia real en disco:

| Ruta declarada | Existe | Tamaño |
|---|---|---|
| `calc/diseno.md` | sí | 3063 B |
| `calc/engine.py` | sí | 14186 B |
| `calc/test_engine.py` | sí | 11195 B |
| `calc/evidencia_forge.md` | sí | 4297 B |
| `calc/revision.md` | sí | 3832 B |
| `calc/plan_correccion.md` | sí | 8426 B |
| `calc/_r1_test_out.txt` | sí | 165 B |
| `calc/cierre.md` | sí | 4570 B |

**Todos los archivos prometidos por `cierre.md` existen.** No promete ningún archivo inexistente.

Las decisiones D1-D6 descritas en `cierre.md` se corresponden con lo verificado por lectura en
`engine.py` (sección 3): límite `MAX_DEPTH = 60` con contador de profundidad y red `except RecursionError`;
rechazo de `complex` en `^`; validación de tipos en `evaluate`; léxico ASCII estricto; `math.isfinite`
en literales y en resultados; finitud de variables. La evidencia citada en `cierre.md`
("Ran 54 tests, 0 failures", código de salida 0) se reproduce literalmente en la ejecución de esta ronda.

`cierre.md` declara explícitamente que la revisión final de SENTINEL quedaba PENDIENTE y que el veredicto
`rejected` de `revision.md` se refiere al estado previo a los parches; esta revisión final lo cierra.

---

## 5. Observaciones residuales (no bloqueantes, no son defectos de D1-D6)

Se registran por transparencia; ninguna invalida el veredicto y ninguna exige parche en esta ronda.

1. **Profundidad de paréntesis anidados más restrictiva que el nominal.** El límite `MAX_DEPTH = 60`
   se aplica por nivel de descenso recursivo, y cada nivel de paréntesis consume varios niveles
   (`_parse_expr` -> `_parse_term` -> `_parse_unary` -> `_parse_primary`). Medición real por bisección:
   el máximo de paréntesis anidados aceptados es **14** (`n=13` y `n=14` -> `1.0`; `n=15` ->
   `CalcError: expresión demasiado profunda at position 15`). Es decir, `MAX_DEPTH = 60` equivale
   en la práctica a ~14 niveles de anidamiento. No es un fallo de seguridad (el error es controlado y
   determinista), pero es una discrepancia entre el valor nominal del límite y el comportamiento observable,
   ya anticipada como riesgo en `cierre.md`.
2. **Posición reportada en el error de profundidad.** El `CalcError` de profundidad apunta al token
   actual (`position 15` en el caso de paréntesis), no al paréntesis de apertura que lo originó. Cosmético,
   pero afecta a la usabilidad del mensaje.
3. **Literales en notación exponencial no soportados.** `1e308`, `1e5`, `2e3` ->
   `CalcError: token inesperado at position 1`. El léxico solo reconoce dígitos y punto; no es un defecto
   de seguridad (se rechaza de forma controlada, sin excepción no controlada) y no está cubierto por
   `diseno.md` ni por D1-D6, pero conviene documentarlo como limitación conocida del contrato.
4. **`sqrt(-1)`** produce `CalcError: error de evaluación: math domain error at position 0` (mensaje
   genérico que envuelve el `ValueError` de `math.sqrt`), en lugar de un mensaje específico de dominio.
   Controlado y sin fuga de excepción; solo afecta a la claridad del mensaje.

Ninguno de estos cuatro puntos es un defecto de seguridad D1-D6, no produce excepción no controlada,
no devuelve `complex`/`inf`/`nan`, y no rompe el contrato `evaluate -> float`.

---

## 6. Defectos encontrados en esta ronda

**Ninguno.** Los seis defectos D1-D6 de `calc/revision.md` están corregidos en `calc/engine.py` y cada uno
tiene una prueba de regresión en `calc/test_engine.py` que pasa. La suite se ejecuta realmente con
54 pruebas y 0 fallos. `calc/cierre.md` no promete archivos inexistentes.

---

## 7. Veredicto final

# approved

Criterio aplicado: (a) `python calc/test_engine.py` ejecutado de verdad devuelve `Ran 54 tests, 0 failures`
con error estándar vacío; (b) las seis correcciones D1-D6 de `calc/revision.md` / `calc/plan_correccion.md`
están presentes en `calc/engine.py` y verificadas por lectura dirigida, anclas de línea y sondeo ejecutable;
(c) `calc/cierre.md` lista solo entregables que existen en disco.

Se mantienen como riesgo documentado (no bloqueante) la profundidad efectiva de anidamiento (~14 niveles),
la posición reportada en el error de profundidad, la no soporte de notación exponencial y el mensaje genérico
de `sqrt(-1)`.

