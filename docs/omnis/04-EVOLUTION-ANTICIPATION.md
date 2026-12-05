# 04 | Anticipación y automejora verificable

## Anticipation 2.0
Reutilizar AnticipationService: evento -> contexto mínimo -> candidato -> capacidad -> autorización -> preparación/ejecución -> evidencia -> feedback. Mantener SOURCE_PLANNING_READY cerrado hasta validar las capacidades reales (M15). Perfil Discreto: responde sin iniciativas espontáneas; Copiloto: sugerir/preparar borradores aislados, revisión de efectos; Full: solo acciones ya cubiertas por grants vigentes. Observación, retención, envío, ejecución e interrupciones independientes. Respetar horario, silencio, presupuesto de atención, supresión y estado de misión.

Candidatos: test omitido, requisito contradictorio, error repetido, recurso a punto de agotarse (solo métricas conocidas), tarea que cumple dependencias, preparación de handoff, contexto de proyecto reabierto. Puntuar relevancia R, confianza C, beneficio B, frescura F, riesgo K, coste de interrupción I y coste computacional T, todos 0..1; heurística inicial `U=0.30R+0.25C+0.20B+0.10F-0.20K-0.10I-0.05T`. Umbrales experimentales: U>=0.60 preparar, 0.35..0.60 sugerir, inferior no interrumpir. Riesgo prohibido, revocación o falta de permiso son gates duros, no factores compensables. No convertir puntuación en probabilidad; calibrar usando feedback humano y cobertura. Silencio no significa aprobación, éxito autónomo no demuestra preferencia.

## Evolution pipeline
1. Ingesta de episodios autorizados: tarea, entorno, estrategia, acciones tipadas, verificación, coste, fallo, feedback y procedencia. No almacenar prompts de sistema, secretos, razonamiento interno ni datos de proyectos fuera de ámbito. Datos sintéticos para entrenar/evaluar por defecto.
2. Análisis de fallos: agrupar por causa y versión, identificar recurrentes, excluir fallos de disponibilidad sin confundir con calidad. Separar efecto reportado y verificado; registrar denominador total y faltantes.
3. Proponer candidato: skill, selector, regla, orden de herramientas, plantilla de contexto, policy de routing dentro de límites. Cada candidato inmutable por revisión, parent, digest, condiciones, verificador, alcance, coste y rollback. Usar CapabilityWorkshop para validar, aprobar, activar, revocar, rollback. No otro catálogo productivo.
4. Evaluar con replay de fixtures cuando proceda, shadow mode sin efectos, sandbox certificado para acciones, holdout por aplicación/versión/idioma y variantes. CUA Bench: task setup, oracle, evaluator independiente, reward; registrar versiones. No usar oracle como entrada del agente. Bench simulado no acredita escritorio físico. Probar errores, datos fuera de distribución y acciones prohibidas.
5. Selección: comparar candidato y baseline con los mismos episodios y entorno, mismos presupuestos y seeds cuando aplicable. Métricas task success = verified success / todos los admitidos; unknown y fallos cuentan como no éxito; abortos del usuario reportados por separado y denominador explícito. También P95, coste conocido, tasa de acciones incorrectas, violación de permisos (gate duro), tiempo humano de supervisión/corrección y regresiones.
6. Promoción: política inicial exige >=100 pares de evaluación para skills de bajo riesgo (si no, solo candidato), cero violaciones, ninguna regresión crítica, mejora >=5 puntos porcentuales de éxito o >=15% de coste/latencia sin degradación de éxito (intervalos bootstrap pareados, margen de no inferioridad definido en G9; si incertidumbre material, no promover). Holdout separado, pruebas nativas donde aplique. No afirmar que 100 casos prueban riesgo cero. Habilidades que mutan recursos requieren autorización de activación según política existente. Canary acotado a ámbito de ensayo autorizado; revertir ante primera violación o degradación sostenida predefinida.
7. Monitor: versionar estrategia activa y registrar métricas posteriores; rollback a revisión conocida si regresión, revocación de fuente, drift de entorno o pérdida de verificador. No restaurar permisos ni efectos al revertir una habilidad.

## Aprendizaje de agentes externos
Aprender de procedimiento observable y resultados, no copiar texto indiscriminado. Ejemplo: Codex detecta que una prueba WPF reproduce una carrera UIA. Guardar candidato de procedimiento con referencias a test/commit, entorno, pasos y postcondición. Probar en fixture distinta; si mejora, integrar al taller. Una afirmación de un agente sin evidencia se marca como hipótesis. Reutilización entre proyectos requiere permiso explícito y sanitización de referencias; los contextos revocados invalidan derivados y datasets no exportados.

## Niveles de automejora
| Nivel | Permitido | Barrera |
|---|---|---|
| L1 | memoria y preferencias explícitas | scope, procedencia, olvido |
| L2 | ajustar estrategias y habilidades | evaluación y política de promoción |
| L3 | routing de modelos ya autorizados | capacidad, coste y consentimiento; no fallback silencioso |
| L4 | reparación de planes pendientes | conservar objetivo y permisos, límites de loop |
| L5 | crear adaptadores/código en worktree | revisión, tests, no desplegar |
| L6 | entrenamiento externo de modelos | dataset opt-in, licencia, redacción y aprobación; no entrenamiento continuo implícito |
Los permisos, políticas de seguridad, binario en ejecución, dependencias, credenciales, configuración de arranque y mecanismos de verificación no se modifican automáticamente. El agente puede preparar PR/reporte, no autoaprobar ni desactivar tests. CUA-S1 es investigación y decide entre opciones acotadas; no sustituye planner ni guard. Su card muestra limitaciones fuera de distribución; validar modelos por idioma y dominio, abstener si no cubren el caso. Pesos opcionales, no incluir en instalador inicial. CUA Bench no requiere adoptar componentes FSL; verificar cada dependencia.

## Métricas y observabilidad
Registrar costo por misión, invocaciones por pregunta, latency end-to-end, verificación y cobertura por aplicación, intervención humana, porcentaje de handoff con prefijo preservado, falsas alertas, regresiones y rollback. Cuando proveedor no expone cuotas/tokens, valor desconocido, no cero. Programar evaluación local por eventos y en ventanas de bajo uso mientras AXX ejecuta; no iniciar tareas sin grants ni prometer que trabaja cuando PC apagada. Reutilizar budgets y scheduler; no segundo orquestador.
