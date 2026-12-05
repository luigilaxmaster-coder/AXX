# Bloque sugerido para AGENTS.md (integración manual)

## AXX OMNIS
Cuando una tarea afecte Sentinel, CUA, agentes conectados, continuidad, anticipación, Magic Pen contextual o Evolution, leer `docs/omnis/README.md` si existe; en su defecto `docs/omnis/00-PREPARACION.md`, `01-ARQUITECTURA.md`, `06-PLAN-GATES.md` y el documento de dominio. Usar la skill `axx-omnis` si está disponible.

Conservar CommandService/ActionExecutor, TaskGraphEngine, ActionLearning, CapabilityWorkshop, task_memory y broker de entrada como autoridades respectivas. No duplicar journals, inventar eventos o ampliar permisos. No repetir efectos unknown, no reactivar misiones canceladas, no saltar gates. Vincular toda evidencia al SHA y entorno. Mantener flags apagados por defecto hasta aceptación de ruta. Una UI, mock o mensaje del modelo no acredita resultado nativo. Proteger secretos y contexto revocado. Trabajar en rama/worktree autorizado, no modificar main ni publicar sin autorización explícita. Documentar blockers y pruebas no ejecutadas.
