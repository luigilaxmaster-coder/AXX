Equipo FORJA · coding avanzado. Misión de prueba real: construir una librería Python pequeña, correcta y probada.

Objetivo: un evaluador de expresiones aritméticas seguro (sin eval ni exec) en la carpeta `calc/`.

Entregables obligatorios (rutas exactas dentro de este Space):
1. `calc/diseno.md` (ATLAS): gramática con precedencia y asociatividad, tokens, árbol sintáctico y errores. Máximo una página.
2. `calc/engine.py` (FORGE): función `evaluate(text: str, variables: dict | None = None) -> float`.
   - Soporta + - * / ^ (potencia, asociativa a la derecha), paréntesis, menos unario, números decimales y variables con nombre.
   - Funciones `sqrt`, `abs`, `min`, `max` con varios argumentos separados por coma.
   - Errores: clase `CalcError(Exception)` con atributo `position` (índice del carácter) para token inválido, paréntesis sin cerrar, división entre cero y variable desconocida.
   - Prohibido usar eval, exec, compile, ast.literal_eval o importar módulos que no sean de la biblioteca estándar.
3. `calc/test_engine.py` (FORGE): al menos 25 pruebas pytest que cubran precedencia, asociatividad de ^, unarios, funciones, variables y cada error con su posición.
4. `calc/revision.md` (SENTINEL): revisión de seguridad y de casos límite del código entregado, con los defectos encontrados y si FORGE los corrigió.
5. `calc/cierre.md` (ATLAS): lista de entregables, decisiones y lo que quedó pendiente.

Reglas:
- Escribe los archivos con write_file; usa rutas que empiecen por `calc/`.
- No inventes resultados de pruebas: si no puedes ejecutarlas, dilo en `cierre.md`.
- SCOUT puede documentar referencias del algoritmo (Pratt o shunting-yard) dentro de `diseno.md`, sin descargar nada.
