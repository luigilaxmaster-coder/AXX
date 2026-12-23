# Plan de corrección FORJA · r1-diagnostico

Diagnóstico del estado real tras T2/T3 (leído, no asumido):

- `calc/engine.py` — 404 líneas. **Sin cambios parciales**: no aparece `RecursionError`, `MAX_DEPTH`, `depth`, `isfinite`, `complex`, `isascii`, `OverflowError`, `isinstance(text`, `isinstance(variables`, `Mapping`, `demasiado`, `fuera de rango` (grep real sobre el archivo → todas las listas de líneas vacías). Los anclajes de `revision.md` siguen en su sitio (p. ej. `return left ** right` en L323, `except (TypeError, ValueError)` en L397).
- `calc/test_engine.py` — 339 líneas, 48 funciones `test_` (L89…L309). **Sin pruebas nuevas** para D1-D6 (grep: `RecursionError`, `complex`, `isfinite`, `OverflowError`, `demasiado`, `fuera de rango` → sin resultados).
- `calc/revision.md` — 20109 bytes, veredicto `rejected`, defectos D1-D6 con pruebas ejecutadas.
- `calc/diseno.md`, `calc/evidencia_forge.md` — intactos (referencia de contrato §1/§2/§5).

Conclusión: T2/T3 no dejaron ningún rastro; el parche debe aplicarse desde cero sobre el código actual.

---

## 1. Mapa D1-D6 → anclajes reales (línea/función)

| D | Anclajes en `calc/engine.py` (líneas reales leídas) | Función |
|---|---|---|
| **D1** RecursionError sin controlar | `_parse_expr` L203, `_parse_term` L212, `_parse_unary` L221, `_parse_power` L229, `_parse_primary` L238, `_parse_args` L272 (descenso recursivo); `_eval` L292 (evaluación recursiva); `evaluate` L365-403 (sin `try/except RecursionError`) | Parser + `_eval` + `evaluate` |
| **D2** retorno `complex` | L322-323: `if node.op == "^": return left ** right` (rama `^` de `Binary` en `_eval`) | `_eval` |
| **D3** `AttributeError`/`OverflowError` | L387 `if text.strip() == "":` (asume `str`); L392 `for key, value in variables.items():` (asume `dict`); L396 `vars_dict[key] = float(value)`; L397 `except (TypeError, ValueError)` (sin `OverflowError`) | `evaluate` |
| **D4** dígitos Unicode | `_read_number` L110: L113 y L122 `self.text[i].isdigit()`; L131 `value = float(self.text[start:self.pos])`; `next_token` L150 `if ch.isdigit() or ch == ".":` y L153 `if ch.isalpha() or ch == "_":` | `Lexer` |
| **D5** `inf` silencioso | L131 `value = float(...)` (literal sin finitud); L304-323 operaciones binarias de `_eval` (sin `math.isfinite`); L323 `**` | `Lexer._read_number` + `_eval` |
| **D6** `nan`/`inf` desde `variables` | L396 `vars_dict[key] = float(value)` (acepta `float("nan")`/`float("inf")`) | `evaluate` |

Anclajes en `calc/test_engine.py` para las pruebas nuevas: helpers `_assert_eq` L37 y `_assert_err` L44; última prueba actual `test_error_sqrt_negative` L309; runner `_run_all_tests` L318. Las 6 pruebas nuevas se insertan **antes de L318** (bloque nuevo «Regression: SENTINEL D1-D6»), sin tocar las 48 existentes.

---

## 2. Parche mínimo propuesto (por defecto)

**D3** (L387-398 de `evaluate`):
1. Antes de L387: `if not isinstance(text, str): raise CalcError("expresión no textual", 0)`.
2. Antes de L392: `if variables is not None and not isinstance(variables, dict): raise CalcError("mapa de variables inválido", 0)`.
3. L397: ampliar a `except (TypeError, ValueError, OverflowError)`.

**D4** (`Lexer`):
1. L113 y L122: `self.text[i].isdigit()` → `self.text[i] in "0123456789"`.
2. L150: `ch.isdigit()` → `ch in "0123456789"`.
3. L153: `ch.isalpha() or ch == "_"` → `ch.isascii() and (ch.isalpha() or ch == "_")`.
   → cualquier carácter no ASCII cae en el `raise CalcError("carácter inválido", start)` final de `next_token` (L165), coherente con `diseno.md` §2.

**D6** (L396): tras `float(value)`, comprobar `math.isfinite(...)`; si no → `CalcError("valor de variable inválido", 0)`.

**D5**:
1. En `_read_number`, tras L131: `if not math.isfinite(value): raise CalcError("número fuera de rango", start)`.
2. En `_eval`, rama `Binary` (L304-323): capturar el resultado de cada operación y, si `not math.isfinite(result)`, `raise CalcError("resultado fuera de rango", node.position)` (aplica a `+ - * / ^`).

**D2** (L322-323): en la rama `^`, `result = left ** right`; si `isinstance(result, complex)` → `raise CalcError("resultado complejo no permitido", node.position)`; si no, `return float(result)`.

**D1**:
1. En `Parser.__init__` (L182) añadir `self.depth = 0`; en `_parse_expr`/`_parse_unary`/`_parse_primary` (entradas recursivas) incrementar/decrementar con `try/finally`, y si `self.depth > MAX_DEPTH` (constante nueva, p. ej. `MAX_DEPTH = 60`) → `CalcError("expresión demasiado profunda", tok.position)`.
2. En `evaluate` (L400-403), envolver `parser.parse()` y `_eval(...)` en `try: ... except RecursionError: raise CalcError("expresión demasiado profunda", 0) from None` (red de seguridad si el parser iterativo no cubre `_eval`).

Ningún parche introduce `eval`/`exec`/imports nuevos (solo se usa `math`, ya importado en L8).

---

## 3. Prueba de aceptación ejecutable por defecto

Todas van en `calc/test_engine.py` (helpers `_assert_err` L44 / `_assert_eq` L37) y se ejecutan con `python calc/test_engine.py` (pytest no está instalado en este entorno).

| D | Prueba de aceptación (código concreto) | Criterio |
|---|---|---|
| **D1** | `test_regression_d1_recursion` → `_assert_err("+".join(["1"]*993), "expresión demasiado profunda", ...)`; ídem `evaluate("("*197 + "1" + ")"*196)` y `evaluate("-"*984 + "1")` | las tres lanzan `CalcError` (nunca `RecursionError`) |
| **D2** | `test_regression_d2_no_complex` → con `pytest.raises`/`_manual_raises(CalcError)`: `evaluate("(-8)^(1/3)")`; y `_assert_eq("4^(1/2)", 2.0)` + `assert isinstance(evaluate("4^(1/2)"), float)` | `complex` → `CalcError`; caso válido sigue siendo `float` |
| **D3** | `test_regression_d3_bad_types` → por cada uno de los 8 casos de `revision.md` (`evaluate(123)`, `evaluate(None)`, `evaluate(b"1+1")`, `evaluate(["1"])`, `evaluate("1+1", [])`, `evaluate("1+1", "x")`, `evaluate("1+1", 5)`, `evaluate("x", {"x": 10**400})`) comprobar que se lanza `CalcError` | ningún `AttributeError`/`OverflowError` escapa |
| **D4** | `test_regression_d4_unicode_digits` → `_assert_err("\u00b2", "carácter inválido", 0)`; `_assert_err("\u0661\u0662", "carácter inválido", 0)`; `_assert_err("1\u00b2", "carácter inválido", 1)` | sin `ValueError`; no ASCII = `CalcError` |
| **D5** | `test_regression_d5_huge_numbers` → `_assert_err("9"*400, "número fuera de rango", 0)`; `_assert_err("1e308*1e308".replace("e308","0"*308), "resultado fuera de rango", ...)` (o `evaluate("x", {"x": 1e308})` + `"x * x"`) | sin `inf` silencioso |
| **D6** | `test_regression_d6_nan_inf_vars` → `_assert_err("x", "valor de variable inválido", 0, {"x": float("nan")})`; ídem `{"x": float("inf")}` y `{"x": "nan"}` | `nan`/`inf` rechazados en `variables` |

Criterio global de aceptación: `python calc/test_engine.py` → `Ran 54 tests, 0 failures` (48 actuales + 6 nuevas).

---

## 4. Orden de ejecución

1. **D3** — validación de tipos de entrada en `evaluate` (L387-398). Base: todo lo demás llama a `evaluate`.
2. **D4** — léxico ASCII estricto en `Lexer` (L113, L122, L150, L153). Independiente, pero antes de tocar `_eval`.
3. **D6** — finitud de `variables` (L396). Comparte zona con D3; aplicarla justo después para no reabrir el mismo bloque.
4. **D5** — finitud de literales (L131) y de resultados binarios (`_eval` L304-323).
5. **D2** — rama `^` (L322-323), dentro del mismo bloque de `_eval` ya abierto por D5 (evita dos pasadas).
6. **D1** — límite de profundidad en `Parser` (L179-272) + red `RecursionError` en `evaluate` (L400-403). Va al final porque toca la estructura del parser y debe conservar las 48 pruebas verdes.
7. **Pruebas** — añadir las 6 funciones de regresión en `calc/test_engine.py` antes de `_run_all_tests` (L318).
8. **Verificación** — `python calc/test_engine.py` (esperado 54/0) + reejecutar las sondas de `revision.md` (`_sentinel_probe4/10/11/13/14`) para confirmar que D1-D6 ya no reproducen el fallo.
9. **Cierre** — actualizar `calc/evidencia_forge.md` y redactar `calc/cierre.md` (ATLAS).

Riesgos: el parche D1 puede cambiar la posición reportada en errores de paréntesis anidados (mantener el comportamiento documentado en `diseno.md` §5: `((1+2)` → posición 0); D5/D2 pueden cambiar resultados que antes eran `inf`/`complex` — es aceptable porque ambos violaban el contrato, pero debe constar en `evidencia_forge.md`.
