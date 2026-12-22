# Diseño del evaluador de expresiones (`calc/engine.py`)

Referencia para FORGE. Algoritmo: descenso recursivo (estilo Pratt / shunting-yard); sin descargas.

## 1. Contrato

`evaluate(text: str, variables: dict | None = None) -> float`. Devuelve siempre `float` (enteros → coma flotante); `variables` mapea nombre → `int`/`float` (`None` = `{}`). Prohibido `eval`, `exec`, `compile`, `ast.literal_eval`; solo biblioteca estándar (`math`). Los espacios se ignoran.

## 2. Tokens (cada uno guarda su índice de carácter)

`NUMBER` = `12`, `12.5`, `.5`, `12.` · `IDENT` = `[A-Za-z_][A-Za-z0-9_]*` · `OP` = `+ - * / ^` · `LPAREN`/`RPAREN`/`COMMA` · `EOF`. `IDENT` seguido de `(` es llamada; sin `(` es variable. Cualquier otro carácter (`$`, `#`, `!`, `%`, `.` suelto) es token inválido.

## 3. Gramática, precedencia y asociatividad

```
expr    := term (('+' | '-') term)*
term    := unary (('*' | '/') unary)*
unary   := ('-' | '+') unary | power
power   := primary ('^' unary)?
primary := NUMBER | IDENT | IDENT '(' args ')' | '(' expr ')'
args    := expr (',' expr)*
```

| Nivel | Operadores | Asociatividad |
|---|---|---|
| 4 | `^` | **derecha** |
| 3 | unario `-` `+` | prefijo |
| 2 | `*` `/` | izquierda |
| 1 | `+` `-` | izquierda |
| 0 | `(` `)` `,`, llamadas | — |

- **`^` asociativa a la derecha**: `2^3^2 = 2^(3^2) = 512`.
- **El menos unario tiene MENOR prioridad que `^`**: `-2^2 = -(2^2) = -4`; pero `2^-3` es válido (el exponente admite unario). Es más fuerte que `*` y `/`: `-2*3 = -6`, `2*-3^2 = -18`.
- Unarios repetibles: `--3 = 3`, `-+-2 = 2`. Funciones: `sqrt`, `abs` (1 argumento exacto); `min`, `max` (1 o más), argumentos de izquierda a derecha: `max(1+2, 3*4)`.

## 4. AST

`Num(value, position)` · `Var(name, position)` · `Unary(op, operand, position)` · `Binary(op, left, right, position)` · `Call(name, args, position)`. `position` = índice del token que origina el nodo (identificador, signo, operador). Flujo: lexer → parser (una función por nivel) → evaluación recursiva. El AST no se muta y puede reevaluarse con otras `variables`.

## 5. Errores: `CalcError(Exception)` con `position: int`

Índice 0-based sobre el texto original; se lanza en léxico, sintaxis o evaluación.

| Caso | `position` | Ejemplo |
|---|---|---|
| Entrada vacía o solo espacios | `0` | `""` → 0 |
| Carácter inválido | índice del carácter | `1 $ 2` → 2 |
| Paréntesis sin cerrar | índice del `(` abierto (el más interno) | `(1+2` → 0 |
| `)` sobrante | índice del `)` | `1+2)` → 3 |
| División entre cero | índice del `/` | `1/0` → 1 |
| Variable desconocida | inicio del identificador | `2*y` → 2 |
| Función desconocida / aridad incorrecta / dominio inválido | inicio del identificador | `foo(1)`, `abs(1,2)`, `sqrt(-1)` → 0 |
| Falta operando o token inesperado | índice del token; `len(text)` si falta al final | `1+` → 2; `*3` → 0 |

El mensaje es libre y descriptivo; `position` debe ser exactamente el indicado (las pruebas dependen de ello). Nunca se evalúa texto como código.
