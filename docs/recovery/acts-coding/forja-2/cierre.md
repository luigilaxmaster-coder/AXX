# Cierre FORJA · r1-cierre

## 1. Entregables y rutas

| Ruta | Contenido | Estado |
|---|---|---|
| `calc/diseno.md` | Diseño y contrato del motor (§1-§5) | Entregado en ronda anterior, sin cambios |
| `calc/engine.py` | Evaluador seguro de expresiones aritméticas | Parches D1-D6 aplicados (r1) |
| `calc/test_engine.py` | Suite de pruebas (48 originales + 6 de regresión D1-D6) | Ampliada en r1 |
| `calc/evidencia_forge.md` | Evidencia de ejecución FORJA | Entregado en ronda anterior |
| `calc/revision.md` | Revisión de seguridad SENTINEL (D1-D6, veredicto `rejected`) | Entregado en r1-diagnóstico |
| `calc/plan_correccion.md` | Plan de corrección FORJA con anclajes y parches | Entregado en r1-diagnóstico |
| `calc/_r1_test_out.txt` | Salida literal de la suite tras el parche | Generado por FORGE en r1 |
| `calc/cierre.md` | Este documento | r1-cierre |

## 2. Decisiones tomadas (D1-D6)

Según `calc/revision.md` (defectos) y `calc/plan_correccion.md` (parche):

- **D1 · RecursionError sin controlar** — Añadido límite `MAX_DEPTH = 60` en `Parser` con contador `self.depth` (incremento/decremento con `try/finally` en `_parse_expr`, `_parse_term`, `_parse_unary`, `_parse_primary`) y red de seguridad `except RecursionError` en `evaluate` que lo traduce a `CalcError("expresión demasiado profunda", 0)`. Nunca escapa `RecursionError`.
- **D2 · `^` podía devolver `complex`** — En la rama `^` de `_eval`: si `isinstance(result, complex)` se lanza `CalcError("resultado complejo no permitido", node.position)`; en caso contrario se devuelve `float`. Casos válidos como `4^(1/2)` siguen siendo `float`.
- **D3 · Tipos de entrada inválidos** — `evaluate` valida `isinstance(text, str)` y `isinstance(variables, dict)` (lanzando `CalcError` si no), y la conversión de variables captura también `OverflowError`. No escapan `AttributeError`/`OverflowError`.
- **D4 · Dígitos Unicode** — Léxico ASCII estricto: dígitos limitados a `"0123456789"` y arranque de identificador con `ch.isascii() and (ch.isalpha() or ch == "_")`. Cualquier carácter no ASCII cae en `CalcError("carácter inválido", pos)`.
- **D5 · Literales/resultados no finitos** — `_read_number` comprueba `math.isfinite(value)` tras `float(...)` (`CalcError("número fuera de rango", start)`); las operaciones binarias de `_eval` comprueban `math.isfinite(result)` y capturan `OverflowError` (`CalcError("resultado fuera de rango", node.position)`). No se devuelven `inf`/`nan` silenciosamente.
- **D6 · Variables `nan`/`inf`** — Tras `float(value)` en `evaluate` se comprueba finitud; valores no finitos → `CalcError("valor de variable inválido", 0)`.

Ningún parche introduce `eval`/`exec`/`compile`/imports nuevos (solo `math`, ya presente).

## 3. Evidencia de verificación real

Fuente única: `calc/_r1_test_out.txt`, salida literal de `run_python {"path":"calc/test_engine.py"}` ejecutado por FORGE tras aplicar los parches:

```
Comando ejecutado: run_python {"path":"calc/test_engine.py"}

Salida estándar:

Ran 54 tests, 0 failures

Errores estándar:

Código de salida: 0

Hubo fallo: No
```

Interpretación literal (sin extrapolar): la suite completa ejecutada en ese momento contabilizó **54 tests, 0 fallos, código de salida 0** (48 pruebas preexistentes + 6 de regresión D1-D6). No se afirma nada más allá de lo que muestra esa salida.

## 4. Riesgos

- El límite `MAX_DEPTH = 60` puede rechazar expresiones legítimas muy anidadas; es un compromiso deliberado entre seguridad y usabilidad (documentado en `plan_correccion.md` §2).
- D5/D2 cambian comportamientos previos que devolvían `inf`/`complex`; era una violación del contrato, pero cualquier consumidor que dependiera de esos valores verá ahora `CalcError`.
- La posición reportada en errores de paréntesis anidados debe mantenerse según `diseno.md` §5 (`((1+2)` → posición 0); conviene confirmarlo en la revisión final.
- `_r1_test_out.txt` refleja una única ejecución; no sustituye a una revisión independiente.

## 5. Pendientes

- **La revisión final de SENTINEL sobre este cierre queda expresamente PENDIENTE.** El veredicto `rejected` de `calc/revision.md` se refiere al estado previo a los parches; falta la validación de SENTINEL sobre `engine.py`/`test_engine.py` ya corregidos para poder dar el proyecto por aprobado.
- Confirmar en esa revisión las sondas de `revision.md` (D1-D6) una a una sobre el código parcheado.
- Verificar el caso de posición de error en paréntesis anidados (riesgo anterior) si SENTINEL lo considera necesario.
