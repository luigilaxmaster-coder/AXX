# Auditoría independiente de autoridad PRESENCE

La revisión parte de `4861d2b3d01c5aa9555cf945c6e6e1d750119186` en la rama aislada `codex/presence-independent-audit`. Las correcciones se encuentran en `backend/permission_broker.py` y en las secciones de iniciativa y promoción de `backend/live/presence.py`. El checkout de FINAL CONVERGENCE queda fuera del ámbito de edición.

## Hallazgos reproducidos y correcciones

| ID | Prioridad | Reproducción inerte en la base | Corrección local |
| --- | --- | --- | --- |
| AUTH-01 | Alta | Un perfil Personal aceptado con `scope.app=[chrome]` autoriza navegación a Edge cuando la concesión de conversación usa `all_apps=true`. El perfil solo aportaba exclusiones. También se ignoraban selectores de dispositivo y límites positivos. | `evaluate` y `admit` intersectan el alcance completo del perfil con el alcance de conversación. Exigen datos suficientes para evaluar los límites. Las concesiones de captura verifican el objetivo antes de emitirse. Los selectores de aplicación, proceso o ventana producen una concesión CU ligada a una ventana exacta. |
| AUTH-02 | Alta | Autorizar P6, guardar el perfil como P1 y volver a aceptarlo mantiene una conversación anterior en P6 con navegación permitida. Reactivar otra revisión del mismo nivel también revive la concesión anterior. | Todas las lecturas y admisiones exigen coincidencia de `profile_revision` y nivel. `status` retira la delegación incompatible. La renovación compatible conserva la aceptación, mientras que una revisión distinta requiere aplicar el perfil vigente. |
| AUTH-03 | Media | Una iniciativa I4 obtiene `ALLOW` cuando `authorized` se omite. La ruta Live llamaba al gobernador sin una decisión del broker. | Preparar y actuar requieren `authorized is True`. El integrador de Live obtiene esa decisión mediante resolución tipada y evaluación del broker. La sugerencia sigue su política de iniciativa. La prueba reproduce decisiones, sin ejecutar acciones. |
| AUTH-04 | Media | Tras dos validaciones con `holdout_ok=false`, `active_eligible` es falso, pero `promote_learning(...holdout_passed=True)` promueve el elemento a activo. | La promoción exige elegibilidad vigente y un booleano `True` estricto. Una petición posterior no puede omitir el fallo de elegibilidad registrado. |

La duración `scope.duration.minutes` del perfil se calcula desde `accepted_at`. Renovar una concesión no desplaza ese vencimiento. El TTL de CU y Sentinel queda limitado por el plazo restante.

Una concesión continua CU/Sentinel solo se emite cuando su autoridad puede hacer vinculantes las restricciones. Presupuesto, agenda y selectores de actor o recurso no representables siguen sujetos a validación por operación. En esos casos no se genera una concesión amplia de escritorio. Los comandos deterministas cubiertos conservan su admisión ordinaria.

## Pruebas y evidencia

Las pruebas utilizan SQLite temporal, relojes controlados y sustitutos de CU, Sentinel y resolución de ventanas. No abren micrófono, no envían solicitudes de modelo y no ejecutan efectos de escritorio.

- `backend/tests/test_presence_independent_authority.py` añade casos de alcance positivo, identidad ausente, presupuesto sin datos, vencimiento absoluto, captura fuera del alcance, revisión antigua, P6 repetido, recuperación y revocación de una admisión pendiente.
- Antes de corregir el broker, la primera ejecución de esa suite produjo cinco fallos y tres casos aprobados, contando los fallos de subtests que informa pytest. El registro está en `build/independent-authority/baseline.txt`.
- La suite independiente ampliada pasó once casos y dos subtests en `build/independent-authority/independent-final.txt`.
- Las suites independiente, perfiles, autorización y Project Simplicity pasaron sesenta casos y dos subtests en `build/independent-authority/final-expanded.txt`.
- `git diff --check` pasó en el árbol revisado. La identidad de los archivos y registros se guarda en `build/independent-authority/receipt.json`.

Los resultados acreditan comportamiento de fuente y sustitutos inertes. La aceptación nativa y los efectos físicos siguen pendientes del cierre del incidente de Defender y de una candidata integrada verificable.

## Cobertura que permanece pendiente

- R30, R31, R36 y R48 requieren reevaluación de su alcance en la matriz vigente. Sus recibos históricos no cubren estos contraejemplos ni la candidata corregida.
- La promoción de aprendizaje aún recibe declaraciones de validación y holdout del llamador. Repetir el mismo dato puede incrementar el contador. La corrección de AUTH-04 no prueba independencia de muestras ni establece por sí sola aprendizaje operativo válido.
- `PresenceCoordinator` mantiene aprendizaje y misiones en diccionarios de proceso. Esta revisión no acredita persistencia y recuperación a través de Nexus ni continuidad tras reinicio.
- TaskGraph conserva un punto de admisión transaccional y comprueba la identidad de su lease cuando el llamador aporta `_validate_admission`. Falta recorrer y probar los llamadores de Acts, Spaces, Nexus y Companion para acreditar que todos aportan la autoridad efectiva y su revocación.
- Los límites de presupuesto y número de acciones requieren datos de uso. Esta revisión comprueba rechazo por datos ausentes y por límite alcanzado. No demuestra contabilidad acumulada independiente del llamador.
- Los filtros de CU/Sentinel se validaron al emitir o renovar la concesión. Falta una prueba de revocación concurrente durante un efecto real y de cambios de política mientras un grant subordinado permanece activo.
- No se verificaron pairing, revocación física móvil, identidad de usuario/dispositivo, root/junction de archivos ni transferencia entre equipos. R49, R50, R61 y R66 mantienen su evidencia y sus pendientes anteriores.

La aceptación PERSONAL vigente permite repetir operaciones rutinarias cubiertas y renovar tras reapertura sin otra aceptación del propietario. Cambiar la política, superar el plazo o revocarla invalida esa continuidad conforme al alcance solicitado.
