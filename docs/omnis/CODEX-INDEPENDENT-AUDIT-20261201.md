# Auditoría independiente de OMNIS

La revisión parte de `bbc977d` sobre `codex/axx-omnis`. El candidato procede
de `c1a53cc`. Al entrar ya había dos cambios locales en archivos Gradle generados.

El instalador Windows, el ejecutable Axx, el backend congelado y el APK
coinciden con los cuatro hashes del handoff. Authenticode devuelve
`NotSigned`. El APK de paquete `com.axx.mobile`, código 52 y minSdk 29
pasó apksigner con API 31 y la huella de certificado documentada. ADB no
mostró un teléfono conectado en esta auditoría. La firma del paquete que
está ahora en el dispositivo y su recorrido físico mantienen evidencia histórica.

La copia previa contiene `Axx.exe.bak` versión **0.23.5**. La carpeta
guardada y el recibo SQLite están presentes. Falta identificar un instalador
previo compatible, ensayar la restauración completa sobre una copia aislada y
demostrar cobertura del perfil del renderer, widgets y configuración musical.

Reensayo posterior `build/omnis/increment-07/preinstall-restore-rehearsal.json`.
Las 11 bases pasan hash, restauración SQLite a copias temporales, equivalencia
lógica e integridad. Los hashes de las tres configuraciones también coinciden.
`evolution3` está presente en el perfil actual y ausente en la copia previa.
Esto deja incompleta la cobertura histórica de los datos de OMNIS. DPAPI sigue
en su ubicación original. Para restaurar una base del manifiesto se usa la
instantánea verificada y se evitan los archivos auxiliares `-wal` y `-shm`.

El monitor de ocho horas se inició como proceso independiente PID 14456 con
los hashes instalados de 0.23.15. Su recibo es
`build/omnis/increment-07/codex-soak-8h-native.jsonl`. La prueba corta original
etiquetó seis segundos como `PASS_8H_SOAK`. El nuevo veredicto exige 28.800
segundos reales, examina interrupciones, coteja la identidad del host, backend
y dueños de listeners, y verifica las dos bases SQLite al inicio y al final.
El ensayo no genera efectos ni inferencias. Las métricas de host no cubren
por sí solas la prueba funcional bajo carga ni el análisis de GPU.

La auditoría de UIA halló que el límite anterior controlaba el número de workers
ociosos pero permitía crear procesos adicionales durante llamadas simultáneas.
La corrección limita admisión concurrente, contempla el plazo de adquisición
y evita publicar un worker ocioso después del cierre. También cierra el
proceso si el handshake inicial no es válido y elimina un pipe stderr sin
consumidor. Pasaron la prueba con dos solicitudes concurrentes y la prueba
de reutilización real con PowerShell. Pasaron 25 pruebas focales de Antigravity,
OMNIS y vault en un grupo y 35 de UIA/Sentinel e integración en otro. El primer
grupo registró un WinError 10038 al cerrar un socket de prueba que queda por
reconciliar. El binario bajo observación precede la corrección UIA.

| Gate | Evidencia comprobada y pendiente |
|---|---|
| G0 | Hashes y baseline instalados cotejados. Falta certificar restauración completa. |
| G1 | Eventos, bases y pruebas de integración disponibles. Falta validar crash/replay en candidato definitivo. |
| G2 | Regresión Sentinel y ruta nativa histórica. Falta repetir percepción/revocación desde el binario definitivo. |
| G3 | Guía nativa histórica y pruebas de contrato. Aceptación de efectos CUA externos pendiente. |
| G4 | Pruebas del transporte Antigravity y evidencia histórica de proveedores. Cobertura de conectores por sesión pendiente. |
| G5 | La prueba maestra escribe el sufijo mediante un callback del harness. Falta demostrar el handoff mutable completo por la ruta instalada. |
| G6 | Guardian detecta omisiones declaradas en código desechable. Falta demostrar la reparación por la ruta instalada. |
| G7 | Leases y fencing probados como componentes. Falta verificación multiagente en espacios de trabajo reales. |
| G8 | El recibo maestro pasa varios indicadores M15 como booleanos explícitos. Falta probarlos a partir del estado efectivo y efectos autorizados. |
| G9 | El evaluador del recibo maestro compara el nombre de la estrategia. No acredita un canary ni resultados operativos independientes. |
| G10 | Android instalado según el despliegue previo. Gateway del PC medido. Falta repetir sincronización, entrada y widgets con el dispositivo presente. |
| G11 | Monitor de ocho horas activo. Falta resultado terminal, análisis de recursos y carga concurrente sobre el candidato correspondiente. |
| G12 | Instaladores cotejados y actualizados previamente según recibos. Firma comercial Windows, rollback integral ensayado y candidato definitivo pendientes. |
