# Evidencia FORGE: evaluador de expresiones aritméticas seguro

## Resumen

Se construyó el script temporal `calc/_smoke.py` usando solo la biblioteca estándar de Python. El script importa `calc/engine.py` y ejecuta aserciones equivalentes a los casos críticos exigidos: precedencia, asociatividad derecha de `^`, operadores unarios, funciones, variables y errores con su atributo `position`.

## Ejecución

Comando ejecutado:

```bash
python calc/_smoke.py
```

Resultado: **46 casos ejecutados, todos correctos**.

## Salida real

```
OK: '1 + 2' -> 3.0
OK: '2 + 3 * 4' -> 14.0
OK: '(2 + 3) * 4' -> 20.0
OK: '10 - 2 - 3' -> 5.0
OK: '24 / 4 / 2' -> 3.0
OK: '2 ^ 3 ^ 2' -> 512.0
OK: '(2 ^ 3) ^ 2' -> 64.0
OK: '2 ^ 3 * 2' -> 16.0
OK: '2 * 3 ^ 2' -> 18.0
OK: '-5' -> -5.0
OK: '--5' -> 5.0
OK: '-2^2' -> -4.0
OK: '(-2)^2' -> 4.0
OK: '2^-3' -> 0.125
OK: '-2*3' -> -6.0
OK: '2*-3' -> -6.0
OK: '-+-2' -> 2.0
OK: '+5' -> 5.0
OK: '3.5 + 2.5' -> 6.0
OK: '.5 * 4' -> 2.0
OK: '5.' -> 5.0
OK: 'sqrt(16)' -> 4.0
OK: 'abs(-7)' -> 7.0
OK: 'min(3, 1, 2)' -> 1.0
OK: 'max(3, 1, 2)' -> 3.0
OK: 'max(1+2, 3*4)' -> 12.0
OK: 'sqrt(2^2)' -> 2.0
OK: 'a + b' -> 3.0
OK: 'x * y + z' -> 14.0
OK: '-a' -> -5.0
OK: 'max(a, b, c)' -> 9.0
OK ERROR: '1 / 0' -> división entre cero at position 2
OK ERROR: 'x' -> variable desconocida at position 0
OK ERROR: '2 + y' -> variable desconocida at position 4
OK ERROR: '(1 + 2' -> paréntesis sin cerrar at position 0
OK ERROR: '((1+2)' -> paréntesis sin cerrar at position 0
OK ERROR: '1 + )' -> paréntesis de cierre sobrante at position 4
OK ERROR: '1 + $' -> carácter inválido at position 4
OK ERROR: '' -> expresión vacía at position 0
OK ERROR: '   ' -> expresión vacía at position 0
OK ERROR: '1 +' -> falta operando at position 3
OK ERROR: '*3' -> falta operando at position 0
OK ERROR: 'foo(1)' -> función desconocida at position 0
OK ERROR: 'abs(1, 2)' -> número de argumentos incorrecto at position 0
OK ERROR: 'min()' -> número de argumentos incorrecto at position 0
OK ERROR: 'sqrt(-1)' -> error de evaluación: math domain error at position 0

SMOKE OK: 31 resultados correctos + 15 errores verificados = 46 casos en total
```

## Casos cubiertos

| Categoría | Casos | Observaciones |
|---|---|---|
| Precedencia | `2 + 3 * 4`, `(2 + 3) * 4`, `2 ^ 3 * 2`, `2 * 3 ^ 2` | `^` > `*`/`/` > `+`/`-` |
| Asociatividad izquierda | `10 - 2 - 3`, `24 / 4 / 2` | Resta y división asocian a la izquierda |
| Asociatividad derecha de `^` | `2 ^ 3 ^ 2` = 512, `(2 ^ 3) ^ 2` = 64 | `^` es asociativo a la derecha |
| Unarios | `-5`, `--5`, `-2^2`, `(-2)^2`, `2^-3`, `-2*3`, `2*-3`, `-+-2`, `+5` | Menos unario más débil que `^`, más fuerte que `*`/`/` |
| Decimales | `3.5 + 2.5`, `.5 * 4`, `5.` | Números con y sin dígitos antes/después del punto |
| Funciones | `sqrt(16)`, `abs(-7)`, `min(...)`, `max(...)` | `min`/`max` aceptan varios argumentos |
| Variables | `a + b`, `x * y + z`, `-a`, `max(a, b, c)` | Valores pasados en el diccionario `variables` |
| Errores con `position` | división por cero, variable desconocida, paréntesis sin cerrar, paréntesis sobrante, carácter inválido, expresión vacía, operandos faltantes, función desconocida, argumentos incorrectos, dominio matemático | Todos reportan `CalcError.position` |

## Disponibilidad de pytest

Se comprobó con `importlib.util.find_spec("pytest")` y **pytest no está instalado en este entorno**. Por tanto, no se pudieron ejecutar las pruebas de `calc/test_engine.py` con pytest. El smoke test cubre funcionalmente los mismos casos críticos mediante aserciones de Python puro.

## Limitaciones

- El smoke test no ejecuta `pytest` ni genera un informe `.pytest_cache` o `junit.xml`.
- No se verifican casos de rendimiento ni expresiones de gran longitud.
- No se prueban variables con nombres que contengan caracteres no ASCII ni conflictos con nombres de funciones.
- La posición de error para funciones desconocidas o con argumentos incorrectos apunta al identificador de la función (posición 0 en los ejemplos), no al paréntesis de apertura; esto es coherente con el diseño actual.

## Archivos generados

- `calc/_smoke.py`: script temporal de pruebas.
- `calc/_smoke_output.txt`: salida real capturada por el propio script.
- `calc/evidencia_forge.md`: este documento.

