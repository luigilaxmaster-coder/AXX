# Revisión de seguridad · calc/engine.py

## Alcance

Revisión de `calc/engine.py` con foco en: uso de `eval`/`exec`/compilación dinámica, imports peligrosos, recursión profunda sin control, números enormes, entradas vacías/tipos inválidos y variables no finitas.

## Hallazgos

### D1 · RecursionError sin controlar

El parser es descenso recursivo (`_parse_expr`, `_parse_term`, `_parse_unary`, `_parse_primary`) y `_eval` también recurre sobre el AST. No hay límite de profundidad ni captura de `RecursionError` en `evaluate`.

**Prueba concreta:**

```python
from calc.engine import evaluate
evaluate("+".join(["1"] * 993))
```

**Resultado:** `RecursionError: maximum recursion depth exceeded`.

### D2 · El operador `^` puede devolver `complex`

La rama `^` hace `return left ** right`. Para bases negativas y exponentes fraccionarios Python devuelve un número complejo.

**Prueba concreta:**

```python
from calc.engine import evaluate
result = evaluate("(-8)^(1/3)")
```

**Resultado:** `result` es `complex` (1+1.7320508075688772j), violando el contrato de devolver `float`.

### D3 · Tipos de entrada inválidos escapan como `AttributeError`/`OverflowError`

`evaluate` asume que `text` es `str` y `variables` es `dict`. Además, `float(10**400)` lanza `OverflowError` que no se captura.

**Pruebas concretas:**

```python
from calc.engine import evaluate

evaluate(123)          # AttributeError: 'int' object has no attribute 'strip'
evaluate(None)         # AttributeError: 'NoneType' object has no attribute 'strip'
evaluate(b"1+1")       # AttributeError: 'bytes' object has no attribute 'strip'
evaluate(["1"])        # AttributeError: 'list' object has no attribute 'strip'
evaluate("1+1", [])    # AttributeError: 'list' object has no attribute 'items'
evaluate("1+1", "x")   # AttributeError: 'str' object has no attribute 'items'
evaluate("1+1", 5)     # AttributeError: 'int' object has no attribute 'items'
evaluate("x", {"x": 10**400})  # OverflowError: int too large to convert to float
```

**Resultado:** se propagan `AttributeError` y `OverflowError` en lugar de `CalcError`.

### D4 · Dígitos Unicode aceptados por `isdigit`

`_read_number` y `next_token` usan `isdigit()`, que acepta caracteres como `²` (U+00B2) o dígitos arábigos orientales (U+0661). Luego `float()` falla con `ValueError`.

**Prueba concreta:**

```python
from calc.engine import evaluate
evaluate("\u00b2")
```

**Resultado:** `ValueError: could not convert string to float: '²'` en lugar de `CalcError`.

### D5 · Literales y resultados no finitos propagados silenciosamente

`_read_number` convierte a `float` sin comprobar `math.isfinite`. Las operaciones binarias tampoco verifican finitud, por lo que `inf` y `nan` pueden devolverse como resultado.

**Pruebas concretas:**

```python
from calc.engine import evaluate

evaluate("9" * 400)          # inf (literal demasiado grande)
evaluate("1e308 * 1e308")    # inf (multiplicación de grandes)
evaluate("2 ^ 1024")         # OverflowError / inf
```

**Resultado:** se devuelve `inf` o se escapa `OverflowError` en lugar de `CalcError` de desbordamiento.

### D6 · Variables `nan`/`inf` aceptadas

La conversión de variables solo captura `TypeError`/`ValueError`, por lo que `float("nan")` y `float("inf")` se aceptan.

**Prueba concreta:**

```python
from calc.engine import evaluate
evaluate("x", {"x": float("nan")})
evaluate("x", {"x": float("inf")})
```

**Resultado:** se evalúan y propagan `nan`/`inf` como resultado.

## Veredicto

**rejected**

Se detectan 6 defectos de seguridad/casos límite (D1-D6). Cada uno se reproduce con una prueba concreta y viola el contrato público del motor: errores deben manifestarse como `CalcError`, resultados deben ser `float` finitos, y entradas/tipos inválidos deben ser rechazados de forma controlada.

