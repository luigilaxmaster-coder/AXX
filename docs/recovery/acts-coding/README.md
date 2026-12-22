# Equipo FORJA · coding avanzado — prueba real (2026-12-21)

**Resultado final: PASS en la app instalada (build 9eb9d7b5, tercera misión).** Las dos primeras misiones destaparon tres defectos de AXX; con los tres corregidos e instalados, el equipo completó revisión, corrección, cierre y aprobación. Detalle de la tercera misión al final.

| Dato | Valor |
|---|---|
| Dónde | AXX instalada 0.37.1 @f607379f, modo de prueba, backend real |
| Space | `f0eba9f88dc84c85a7b62c1ad3780e6a` · tipo TEAM · `forja-coding` |
| Miembros | ATLAS (dueño), FORGE, SCOUT, SENTINEL |
| Proveedor | Ollama Cloud (packs: kimi-k2.7-code / glm-5.4) |
| Misión | `mission-o2-8b7fe017a0af` · 173 eventos · cancelada por mí a las 22:2x |
| Gasto estimado | ≈ 0,42 USD (el bucle consumió la mayor parte) |
| Encargo | [brief-1.md](brief-1.md) |

## Entregables (en [forja-1/](forja-1/), hashes en `SHA256SUMS`)

| Archivo | Act | Estado |
|---|---|---|
| `diseno.md` | ATLAS | Entregado: gramática, precedencia, errores |
| `engine.py` | FORGE | Entregado: Pratt/descenso recursivo, sin `eval`/`exec`, solo `math`, `dataclasses`, `typing` |
| `test_engine.py` | FORGE | Entregado: 48 pruebas |
| `evidencia_forge.md` | FORGE | Entregado: 46 casos de humo |
| `revision.md` | SENTINEL | **No entregado** (misión cancelada) |
| `cierre.md` | ATLAS | **No entregado** (misión cancelada) |

## Verificación independiente (Claude, fuera del Space)

- `pytest test_engine.py` → **48 passed** (`pytest-claude.txt`).
- Casos propios (`independiente.py`): asociatividad `2^3^2=512`, unarios, funciones, variables y posición de cada error → **14/14** (`independiente-claude.txt`).

## Defectos de AXX encontrados durante la prueba

1. **Bucle de pago por respuesta truncada.** Los dos modelos devolvían `finish_reason=length` sin texto; `_route_waiting` lo trataba como fallo temporal y repetía la misma petición hasta 21 veces × 2 modelos. Arreglo: `_route_cloud` devuelve `OUTPUT_TRUNCATED` cuando todos los modelos se cortaron por longitud, y ese error no se reintenta. Prueba: `backend/tests/test_mission_output_truncation.py` (4 pruebas; sin el arreglo se queda reintentando).
2. **IPC de la interfaz congelado con una misión activa.** `ambient_perimeter_sync` era un comando síncrono (hilo principal) que crea la ventana del perímetro; en Windows eso bloquea el bucle de eventos y ninguna llamada nativa vuelve a responder (medido: `/axx-api/health` sin respuesta en 60 s mientras el backend respondía en ~80 ms por HTTP). Arreglo: comando `async` y sondeo ambiental con una sola petición en curso. Prueba: `backend/tests/test_native_window_commands.py`. **Verificado en la app instalada (build 9934a2ea):** 20/20 llamadas nativas respondieron durante una misión activa, máximo 37 ms ([ipc-durante-mision-9934a2ea.txt](ipc-durante-mision-9934a2ea.txt)).
3. **Rondas de reparación descartadas sin ejecutar.** En la segunda prueba (`mission-o2-6ec7c578fcd4`, [brief-2.md](brief-2.md)) ATLAS hizo `calc/inventario.md` y planificó cinco rondas «SENTINEL revisa → FORGE corrige → SENTINEL revisa». El normalizador hacía depender cada revisión de todas las tareas de FORGE, también de las que esperaban esa revisión: ciclo, ninguna tarea lista y la ronda se marcaba fallida sin ejecutar nada (estado final `failed`, solo 1 Act arrancó). Arreglo: una revisión no espera a las correcciones que dependen de ella, y una ronda con un ciclo escrito por el modelo se rechaza y se vuelve a planificar. Prueba: `backend/tests/test_task_graph_review_cycles.py` (sin el arreglo falla). **Verificado en la app instalada:** la tercera misión ejecutó todas sus rondas.

## Otras comprobaciones en la app instalada (build 9934a2ea)

- «Elegir el mejor» en Inteligencia: eligió `gemma4:31b` en «AXX Ultra Geometry» (éxito medido 100 %, 3,4 s) y mostró AX Connect como «protegido · 1 % ≤ reserva 30 %». Después se restauró la selección del propietario (axx1.1 · deepseek-v4.1-flash). Captura: `../evidence-models/elegir-el-mejor-instalado.png`; tabla compactada para ventanas estrechas: `../evidence-models/elegir-el-mejor-compacto.png` (fuente nueva inyectada, aún no compilada).
- Defender activo; los 4 artefactos escaneados sin amenazas; puerta Companion PASS.

## Tercera misión: ciclo completo (build 9eb9d7b5 instalada)

`mission-o2-71c24ae8805b`, mismo encargo ([brief-2.md](brief-2.md)). Estado final **completed**. Entregables y hashes en [forja-2/](forja-2/).

1. **SENTINEL** auditó `engine.py` ejecutando sus propias sondas y lo **rechazó** con 6 defectos (D1 recursión sin control, D2 `^` devuelve `complex`, D3 tipos y desbordamientos que escapan como `AttributeError`/`OverflowError`, D4 dígitos Unicode, D5 resultados no finitos, D6 variables `nan`/`inf`): `revision.md`.
2. El primer intento de **FORGE** se cortó por longitud: AXX devolvió `OUTPUT_TRUNCATED` una vez, sin bucle (arreglo 1 funcionando).
3. **ATLAS** replanificó (`plan_correccion.md`); **FORGE** corrigió el motor y añadió pruebas; **ATLAS** escribió `cierre.md`.
4. La primera revisión final agotó sus pasos; ATLAS abrió otra ronda y **SENTINEL aprobó** (`revision_final.md`). Ninguna ronda quedó bloqueada (arreglo 3 funcionando).

Verificación independiente (Claude, fuera del Space):
- `pytest test_engine.py` → **54 passed** (`pytest-claude.txt`).
- Casos de la primera ronda → **14/14** (`independiente-claude.txt`).
- Defectos de SENTINEL con entradas propias (`defectos.py`) → **7/7 resueltos**: cada uno termina en `CalcError` con posición (`defectos-claude.txt`).
- `engine.py` solo importa `math`, `dataclasses` y `typing`; sin `eval`/`exec`.
