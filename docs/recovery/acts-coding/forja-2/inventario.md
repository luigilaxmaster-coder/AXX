# Inventario real de `calc/` (r1-a · ATLAS)

Solo datos observados leyendo los ficheros. Cada cita indica ruta y rango de líneas.
Mediciones hechas con `ast.parse` sobre `calc/engine.py` y `calc/test_engine.py` (informe auxiliar `calc/_atlas_scan.txt`, generado por `calc/_atlas_scan.py`).

## 0. Listado real de `calc/` (list_files)

| Fichero | Bytes |
|---|---|
| `calc/_check_len.py` | 433 |
| `calc/_check_pytest.py` | 550 |
| `calc/_check_syntax.py` | 216 |
| `calc/_smoke.py` | 3968 |
| `calc/_smoke_output.txt` | 1672 |
| `calc/_smoke_test.py` | 1107 |
| `calc/diseno.md` | 3063 |
| `calc/engine.py` | 12003 |
| `calc/evidencia_forge.md` | 4297 |
| `calc/test_engine.py` | 8880 |

Los tres ficheros que pide la tarea **existen**: `calc/diseno.md`, `calc/engine.py`, `calc/test_engine.py`.
Tamaños medidos: `calc/diseno.md` = 3063 bytes / 2995 caracteres / 55 líneas; `calc/engine.py` = 12003 bytes / 11985 caracteres / 404 líneas; `calc/test_engine.py` = 8880 bytes / 8866 caracteres / 339 líneas.

## 1. `calc/engine.py` — funciones y clases públicas (firma y líneas)

Definiciones de nivel superior (líneas exactas según `ast.parse`):

| Nombre | Firma exacta | Rango | Nº líneas |
|---|---|---|---|
| `evaluate` | `def evaluate(text: str, variables: dict \| None = None) -> float:` | `calc/engine.py:365-403` | 39 |

`evaluate` es **la única función de nivel superior pública** del módulo. La otra función de nivel superior es `_eval` (privada por guion bajo): `def _eval(node: Node, variables: dict[str, float]) -> float:`, `calc/engine.py:292-358`, 67 líneas.

Clases de nivel superior y sus métodos públicos (sin guion bajo inicial):

| Clase / método | Firma exacta | Rango | Nº líneas |
|---|---|---|---|
| `CalcError(Exception)` | `class CalcError(Exception):` | `calc/engine.py:13-26` | 14 |
| `CalcError.__init__` | `def __init__(self, message: str, position: int) -> None:` | `calc/engine.py:21-23` | 3 |
| `CalcError.__str__` | `def __str__(self) -> str:` | `calc/engine.py:25-26` | 2 |
| `Num` | `class Num:` (dataclass frozen: `value: float`, `position: int`) | `calc/engine.py:34-36` | 3 |
| `Var` | `class Var:` (dataclass frozen: `name: str`, `position: int`) | `calc/engine.py:40-42` | 3 |
| `Unary` | `class Unary:` (dataclass frozen: `op: str`, `operand: "Node"`, `position: int`) | `calc/engine.py:46-49` | 4 |
| `Binary` | `class Binary:` (dataclass frozen: `op: str`, `left: "Node"`, `right: "Node"`, `position: int`) | `calc/engine.py:53-57` | 5 |
| `Call` | `class Call:` (dataclass frozen: `name: str`, `args: list["Node"]`, `position: int = 0`) | `calc/engine.py:61-64` | 4 |
| `Token` | `class Token:` (dataclass frozen: `type: str`, `value: Any`, `position: int`) | `calc/engine.py:84-87` | 4 |
| `Lexer` | `class Lexer:` | `calc/engine.py:90-172` | 83 |
| `Lexer.__init__` | `def __init__(self, text: str) -> None:` | `calc/engine.py:91-94` | 4 |
| `Lexer.next_token` | `def next_token(self) -> Token:` | `calc/engine.py:142-172` | 31 |
| `Parser` | `class Parser:` | `calc/engine.py:179-285` | 107 |
| `Parser.__init__` | `def __init__(self, lexer: Lexer) -> None:` | `calc/engine.py:180-182` | 3 |
| `Parser.parse` | `def parse(self) -> Node:` | `calc/engine.py:195-201` | 7 |

Métodos privados de `Lexer` (todos con guion bajo, no públicos): `_peek` `calc/engine.py:96-99` (4), `_advance` `calc/engine.py:101-104` (4), `_skip_spaces` `calc/engine.py:106-108` (3), `_read_number` `calc/engine.py:110-132` (23), `_read_ident` `calc/engine.py:134-140` (7).

Métodos privados de `Parser`: `_advance` `calc/engine.py:184-187` (4), `_expect_rparen` `calc/engine.py:189-193` (5), `_parse_expr` `calc/engine.py:203-210` (8), `_parse_term` `calc/engine.py:212-219` (8), `_parse_unary` `calc/engine.py:221-227` (7), `_parse_power` `calc/engine.py:229-236` (8), `_parse_primary` `calc/engine.py:238-270` (33), `_parse_args` `calc/engine.py:272-285` (14).

Alias de tipo y constantes observadas: `Node = Num | Var | Unary | Binary | Call` en `calc/engine.py:67`; constantes de token `EOF`, `NUMBER`, `IDENT`, `OP`, `LPAREN`, `RPAREN`, `COMMA` en `calc/engine.py:74-80`.

Imports observados en `calc/engine.py`: `from __future__ import annotations` (`calc/engine.py:6`), `import math` (`calc/engine.py:8`), `from dataclasses import dataclass, field` (`calc/engine.py:9`), `from typing import Any` (`calc/engine.py:10`). No hay otros `import` en el fichero.

## 2. `calc/test_engine.py` — casos cubiertos

48 funciones `test_*` (recuento con `ast.parse`). Todas usan los helpers `_assert_eq` (`calc/test_engine.py:37-41`) y `_assert_err` (`calc/test_engine.py:44-58`), con reemplazo manual `_ManualRaises`/`_manual_raises` (`calc/test_engine.py:61-82`) si `pytest` no está disponible. Import de la unidad bajo prueba: `from engine import CalcError, evaluate` (`calc/test_engine.py:29`).

| # | Test | Rango | Caso que cubre (expresión observada en la llamada) |
|---|---|---|---|
| 1 | `test_addition` | `calc/test_engine.py:89-90` | `'1 + 2'` → 3.0 |
| 2 | `test_subtraction` | `calc/test_engine.py:93-94` | `'5 - 3'` → 2.0 |
| 3 | `test_multiplication` | `calc/test_engine.py:97-98` | `'4 * 5'` → 20.0 |
| 4 | `test_division` | `calc/test_engine.py:101-102` | `'8 / 2'` → 4.0 |
| 5 | `test_precedence_add_mul` | `calc/test_engine.py:105-106` | `'2 + 3 * 4'` → 14.0 |
| 6 | `test_precedence_mul_add` | `calc/test_engine.py:109-110` | `'(2 + 3) * 4'` → 20.0 |
| 7 | `test_left_associativity_sub` | `calc/test_engine.py:113-114` | `'10 - 2 - 3'` → 5.0 |
| 8 | `test_left_associativity_div` | `calc/test_engine.py:117-118` | `'24 / 4 / 2'` → 3.0 |
| 9 | `test_power_basic` | `calc/test_engine.py:126-127` | `'2 ^ 3'` → 8.0 |
| 10 | `test_power_right_associativity` | `calc/test_engine.py:130-131` | `'2 ^ 3 ^ 2'` → 512.0 |
| 11 | `test_power_with_parentheses` | `calc/test_engine.py:134-135` | `'(2 ^ 3) ^ 2'` → 64.0 |
| 12 | `test_power_precedence_over_mul` | `calc/test_engine.py:138-140` | `'2 ^ 3 * 2'` → 16.0; `'2 * 3 ^ 2'` → 18.0 |
| 13 | `test_unary_minus` | `calc/test_engine.py:148-149` | `'-5'` → -5.0 |
| 14 | `test_double_unary_minus` | `calc/test_engine.py:152-153` | `'--5'` → 5.0 |
| 15 | `test_unary_minus_weaker_than_power` | `calc/test_engine.py:156-157` | `'-2^2'` → -4.0 |
| 16 | `test_unary_minus_inside_parentheses_power` | `calc/test_engine.py:160-161` | `'(-2)^2'` → 4.0 |
| 17 | `test_unary_minus_in_exponent` | `calc/test_engine.py:164-165` | `'2^-3'` → 0.125 |
| 18 | `test_unary_minus_with_multiplication` | `calc/test_engine.py:168-170` | `'-2*3'` → -6.0; `'2*-3'` → -6.0 |
| 19 | `test_multiple_unary_operators` | `calc/test_engine.py:173-174` | `'-+-2'` → 2.0 |
| 20 | `test_unary_plus` | `calc/test_engine.py:177-178` | `'+5'` → 5.0 |
| 21 | `test_decimal_addition` | `calc/test_engine.py:186-187` | `'3.5 + 2.5'` → 6.0 |
| 22 | `test_decimal_without_leading_zero` | `calc/test_engine.py:190-191` | `'.5 * 4'` → 2.0 |
| 23 | `test_decimal_without_trailing_digits` | `calc/test_engine.py:194-195` | `'5.'` → 5.0 |
| 24 | `test_sqrt` | `calc/test_engine.py:203-204` | `'sqrt(16)'` → 4.0 |
| 25 | `test_abs` | `calc/test_engine.py:207-208` | `'abs(-7)'` → 7.0 |
| 26 | `test_min_multiple_args` | `calc/test_engine.py:211-212` | `'min(3, 1, 2)'` → 1.0 |
| 27 | `test_max_multiple_args` | `calc/test_engine.py:215-216` | `'max(3, 1, 2)'` → 3.0 |
| 28 | `test_function_with_expression_args` | `calc/test_engine.py:219-220` | `'max(1+2, 3*4)'` → 12.0 |
| 29 | `test_nested_function_and_power` | `calc/test_engine.py:223-224` | `'sqrt(2^2)'` → 2.0 |
| 30 | `test_variables_addition` | `calc/test_engine.py:232-233` | `'a + b'` → 3.0 con `{"a": 1, "b": 2}` |
| 31 | `test_variables_precedence` | `calc/test_engine.py:236-237` | `'x * y + z'` → 14.0 con `{"x": 2, "y": 3, "z": 8}` |
| 32 | `test_variable_unary_minus` | `calc/test_engine.py:240-241` | `'-a'` → -5.0 con `{"a": 5}` |
| 33 | `test_variable_in_function` | `calc/test_engine.py:244-245` | `'max(a, b, c)'` → 9.0 con `{"a": 3, "b": 9, "c": 2}` |
| 34 | `test_error_division_by_zero` | `calc/test_engine.py:253-254` | `'1 / 0'` → error "división entre cero", pos 2 |
| 35 | `test_error_unknown_variable_single` | `calc/test_engine.py:257-258` | `'x'` → "variable desconocida", pos 0 |
| 36 | `test_error_unknown_variable_in_expression` | `calc/test_engine.py:261-262` | `'2 + y'` → "variable desconocida", pos 4 |
| 37 | `test_error_unclosed_parenthesis` | `calc/test_engine.py:265-266` | `'(1 + 2'` → "paréntesis sin cerrar", pos 0 |
| 38 | `test_error_nested_unclosed_parenthesis` | `calc/test_engine.py:269-270` | `'((1+2)'` → "paréntesis sin cerrar", pos 0 |
| 39 | `test_error_unexpected_closing_parenthesis` | `calc/test_engine.py:273-274` | `'1 + )'` → "paréntesis de cierre sobrante", pos 4 |
| 40 | `test_error_invalid_character` | `calc/test_engine.py:277-278` | `'1 + $'` → "carácter inválido", pos 4 |
| 41 | `test_error_empty_expression` | `calc/test_engine.py:281-282` | `''` → "expresión vacía", pos 0 |
| 42 | `test_error_whitespace_only_expression` | `calc/test_engine.py:285-286` | `'   '` → "expresión vacía", pos 0 |
| 43 | `test_error_missing_operand_after_operator` | `calc/test_engine.py:289-290` | `'1 +'` → "falta operando", pos 3 |
| 44 | `test_error_missing_operand_before_operator` | `calc/test_engine.py:293-294` | `'*3'` → "falta operando", pos 0 |
| 45 | `test_error_unknown_function` | `calc/test_engine.py:297-298` | `'foo(1)'` → "función desconocida", pos 0 |
| 46 | `test_error_wrong_argument_count_abs` | `calc/test_engine.py:301-302` | `'abs(1, 2)'` → "número de argumentos incorrecto", pos 0 |
| 47 | `test_error_empty_min` | `calc/test_engine.py:305-306` | `'min()'` → "número de argumentos incorrecto", pos 0 |
| 48 | `test_error_sqrt_negative` | `calc/test_engine.py:309-310` | `'sqrt(-1)'` → "error de evaluación", pos 0 |

Runner independiente observado: `_run_all_tests` en `calc/test_engine.py:318-334` y guardia `if __name__ == "__main__":` en `calc/test_engine.py:337-338`.

Cobertura observada por bloques (encabezados de sección en el propio fichero): aritmética básica y precedencia (`calc/test_engine.py:84-118`), potencia y asociatividad derecha (`calc/test_engine.py:121-140`), unarios (`calc/test_engine.py:143-178`), decimales (`calc/test_engine.py:181-195`), funciones (`calc/test_engine.py:198-224`), variables (`calc/test_engine.py:227-245`), errores con posición (`calc/test_engine.py:248-310`).

Casos NO cubiertos por ninguna función `test_*` observada (comprobado recorriendo las 48 funciones): recursión profunda / anidamiento extremo, números enormes (p. ej. `1e308`-like o potencias que desborden), `OverflowError`/`ZeroDivisionError` en `^`, argumentos de `variables` con claves no `str` o valores no numéricos (validación en `calc/engine.py:390-398`), texto no `str`, y reutilización del AST con otras variables.

## 3. `calc/diseno.md` — decisiones fijadas

| Decisión | Cita |
|---|---|
| Contrato único: `evaluate(text: str, variables: dict \| None = None) -> float`; devuelve siempre `float`; `variables` `None` = `{}` | `calc/diseno.md:5-7` |
| Prohibidos `eval`, `exec`, `compile`, `ast.literal_eval`; solo estándar (`math`); los espacios se ignoran | `calc/diseno.md:7` |
| Tokens con índice de carácter: `NUMBER` (`12`, `12.5`, `.5`, `12.`), `IDENT` `[A-Za-z_][A-Za-z0-9_]*`, `OP` `+ - * / ^`, `LPAREN`/`RPAREN`/`COMMA`, `EOF` | `calc/diseno.md:9-11` |
| `IDENT` seguido de `(` es llamada; sin `(` es variable; cualquier otro carácter (`$`, `#`, `!`, `%`, `.` suelto) es token inválido | `calc/diseno.md:11` |
| Gramática por descenso recursivo con niveles `expr`/`term`/`unary`/`power`/`primary`/`args` | `calc/diseno.md:13-25` |
| Tabla de precedencia: `^` nivel 4 asociatividad **derecha**; unario `-`/`+` nivel 3 prefijo; `*` `/` nivel 2 izquierda; `+` `-` nivel 1 izquierda; llamadas y paréntesis nivel 0 | `calc/diseno.md:27-32` |
| `2^3^2 = 512` (asociatividad derecha) | `calc/diseno.md:33` |
| El menos unario tiene **menor** prioridad que `^`: `-2^2 = -4`; `2^-3` válido; más fuerte que `*` y `/`: `-2*3 = -6`, `2*-3^2 = -18` | `calc/diseno.md:33` |
| Unarios repetibles (`--3 = 3`, `-+-2 = 2`); funciones `sqrt`, `abs` (1 argumento exacto), `min`, `max` (1 o más), argumentos de izquierda a derecha | `calc/diseno.md:34` |
| Nodos AST: `Num(value, position)`, `Var(name, position)`, `Unary(op, operand, position)`, `Binary(op, left, right, position)`, `Call(name, args, position)`; `position` = índice del token origen | `calc/diseno.md:36-38` |
| Flujo: lexer → parser (una función por nivel) → evaluación recursiva; el AST no se muta y puede reevaluarse con otras `variables` | `calc/diseno.md:38` |
| Errores: `CalcError(Exception)` con `position: int`, índice 0-based sobre el texto original, lanzado en léxico, sintaxis o evaluación | `calc/diseno.md:40-42` |
| Tabla de `position` por caso: vacío/solo espacios → 0; carácter inválido → índice del carácter; paréntesis sin cerrar → índice del `(` abierto más interno; `)` sobrante → índice del `)`; división entre cero → índice del `/`; variable desconocida → inicio del identificador; función desconocida/aridad/dominio → inicio del identificador; falta operando o token inesperado → índice del token, `len(text)` si falta al final | `calc/diseno.md:44-53` |
| El mensaje es libre y descriptivo; `position` debe ser exactamente el indicado (las pruebas dependen de ello); nunca se evalúa texto como código | `calc/diseno.md:55` |

## 4. Notas de método

- Nada de este fichero procede de ejecutar `engine.py`: solo lectura estática (`ast.parse`) y lectura literal de los tres ficheros pedidos.
- Los recuentos de líneas son `end_lineno - lineno + 1` sobre el AST de Python.
- No se ha modificado ningún fichero preexistente de `calc/`; solo se añaden `calc/inventario.md` y los auxiliares `calc/_atlas_scan.py` / `calc/_atlas_scan.txt` (marcados con prefijo `_`, como los auxiliares previos del equipo).
