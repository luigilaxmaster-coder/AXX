# Recuperación: percepción, inferencia y custodia

Rama `codex/axx-omnis`; checkpoint de entrada `a01fd38`. Continúa los
checkpoints `5781836` y `0a53267`. No cambia versiones ni instalación estable.
Este informe registra pruebas de fuentes con fingerprints en sus recibos;
ninguna cierra por sí sola G0–G12. Evidencias privadas bajo
`build/omnis/increment-04/`, excluidas de Git.

## Recuperación real

`native-durable-restart.json`: PASS_NATIVE_DURABLE_RESTART. Nuevo proceso Tauri,
nueva instancia backend, mismo hash de binario; relectura independiente de los
archivos y objetivo originales, watch restaurado y recibos de comandos intactos.
La autorización Sentinel no se restaura después de reiniciar. No repite efectos.

`native-restart-2.json` conserva su FAIL. El proceso se bloqueó en el retorno del
comando de foco, antes de crear el overlay. El journal registró foco exitoso y
ningún clic. Solo se detuvo el host propio identificado. La causa de ese bloqueo
nativo continúa abierta; la recuperación posterior no borra el fallo.

## REFLEX y observación combinada

`reflex.py` responde una lista cerrada de preguntas simples a partir de la escena
autorizada: ventana, etiquetas observadas, deltas y señales de error. No infiere
intenciones ni resultados de misiones. Preguntas compuestas pasan al proveedor
seleccionado. Conserva las barreras de fuente, destinatario, generación, frescura
y turno sin herramientas. La respuesta informa `axx-reflex / deterministic` y
mantiene el destinatario solicitado como metadata, sin cambiar preferencias.
No se habilita aún para grants sin permiso de envío.

El worker UIA puede obtener árbol y JPEG de la misma ventana en un proceso.
Valida HWND/PID, nacimiento y título nativo antes/después; AXX vuelve a validar
geometría, sesión, nacimiento, imagen negra y tamaño. El JPEG no entra en tokens
UIA ni en EventHub/escenas. Se mantiene la captura separada para overview.
Corregido el caso WPF donde Name de accesibilidad reemplazaba erróneamente el
título nativo de la ventana.

| Métrica | Antes combinado (`native-reflex-3.json`) | Después (`native-reflex-combined.json`) |
|---|---:|---:|
| Observación inicial, una muestra | 4318,601 ms | 2599,107 ms |
| Fuente inicial lista, una muestra | 5787,031 ms | 3912,992 ms |
| Pregunta caliente, 40 muestras P50 / P95 | 138,626 / 538,141 ms | 134,776 / 203,794 ms |
| Pregunta caliente P99 observado | 858,567 ms | 1220,734 ms |
| Cuatro preguntas concurrentes, 32 muestras P50 / P95 | 251 / 763,7 ms | 208,4 / 710,5 ms |
| Cambio detectado, una muestra | 7715,46 ms | 3095,14 ms |

Son ensayos nativos de desarrollo con IPC y WPF propios, no un estudio de
distribución fría ni la aceptación instalada. P99 caliente empeoró; no se oculta.
Ambos ensayos REFLEX hicieron cero llamadas upstream. No comparan razonamiento
general con un modelo. Medición por etapa: cola, identidad, UIA, captura,
normalización, escena, journal/proyección y ensamblado. Streaming/primer token,
OCR por regiones y una distribución fría suficiente continúan pendientes.

## Custodia y presupuesto

`vault.py` reutiliza `credentials/AXX_API_*.bin`. Las escrituras nuevas contienen
un envelope versionado cifrado con DPAPI del usuario y ligado a la conexión
(nombre, endpoint, protocolo, tipo y referencia), no al modelo. ACL protegida
usuario/SYSTEM, temporal único, fsync, readback y replace atómico. Reemplazar una
clave publica una referencia nueva y revisión de credencial; si falla el config
anterior sigue válido. Leer un blob DPAPI antiguo no migra la instalación estable.
No hay getter HTTP/IPC de secretos ni fallback plaintext. Cada worker recibe
solo claves de sus rutas elegibles; no hereda el host token u otras claves.

`budget.py` usa ResourceGovernor/cost_ledger existentes y reservas SQLite con
BEGIN IMMEDIATE, importes microUSD, límites globales/proveedor/día y ámbitos
opcionales proyecto/misión/subsistema. Una inferencia autónoma como máximo,
reserva humana configurable, identidad exacta y precios con caducidad. No hay
recargas, cambio de cuenta o fallback pagado. Estimación textual conservadora;
imágenes/archivos requieren otro límite revisado. Respuesta sin usage retiene
estimación; entrega incierta retiene dinero y propietario al reiniciar. La
identidad admitida nunca se reenvía automáticamente.

La conciliación ahora lee correctamente los contadores del error anidado del
adaptador: un rechazo anterior al envío libera su reserva. Un rechazo HTTP
terminal conocido libera concurrencia pero retiene el importe estimado hasta
contar con evidencia de facturación; 5xx/desconexiones siguen inciertos. Se
propaga el status HTTP local sin incorporar contenido de respuesta al journal.
La política es opt-in de backend: falta configuración visual y migración general
de todas las familias de credenciales/OAuth. No se modificó providers.json estable.

## Proveedores reales

Catálogos: `provider-auth-discovery.json` prueba consulta, no inferencia ni saldo.
La API de catálogo Ollama no acreditó que la clave pudiera generar respuestas.

- `cloud-intelligence/receipt.json`: FAIL preservado. Exactamente un intento
  `axxx3 / gemma4:31b`, HTTP 401 registrado en router.db. No ACK ni efecto pendiente.
  Outbox original `unknown`, reserva 0,000413 USD retenida. No reenvío, no cambio
  de cuenta, ni aceptación Ollama Cloud. El rechazo no se presenta como gasto
  facturado ni como saldo agotado.
- `receipt-remaining-claude-preflight-failure.json`: fallo de configuración antes
  de inferencia por nombre ACT duplicado. Se preservó; la continuación comprobó
  que no existía misión, outbox ni intento Claude antes de continuar.
- `receipt-remaining-claude.json`: PASS_REAL_CLAUDE_TYPED_MISSION_HANDOFF.
  `axx1 / claude-sonnet-5-5`, transporte HTTP real, 3943 ms en una muestra,
  receptor/modelo verificado, un efecto tipado pendiente, prefijo intacto y replay
  sin otro envío. Petición humana explícita de aceptación; conserva el propietario
  autónomo Ollama incierto y sus recursos separados. Coste calculado con usage y
  tarifas configuradas: 0,003456 USD. No acredita factura, saldo ni instalación.

Límites de aceptación 0,25 USD Ollama y 0,50 USD Claude, total 0,75 USD; son
límites de admisión estimada, no garantía de factura. No se copiaron claves.
La validación general con Gemini/OpenAI/OAuth y todas las funciones por proveedor
sigue pendiente. ChatGPT Direct permanece separado del transporte Codex.

Fuentes primarias consultadas: [Ollama compatibilidad](https://docs.ollama.com/api/openai-compatibility),
[Ollama precios](https://ollama.com/pricing),
[Claude precios](https://platform.claude.com/docs/en/about-claude/pricing),
[SIWC oficial](https://developers.openai.com/siwc/token-sharing-open-source).
SIWC requiere una integración nueva oficial; no se reactiva el adaptador retirado.

## Rollback y aceptación pendiente

Flags OMNIS OFF por defecto. SOURCE_PLANNING_READY=False. Backup/rollback estable
no se ejecuta porque no se instala ni publica. El esquema presupuestario es
aditivo y sus reservas deben conservarse al volver a una revisión anterior:
borrarlas pierde el control del gasto incierto. Los nuevos blobs requieren este
lector; no migrar credenciales estables hasta aceptar reversibilidad del candidato.

Siguen abiertos eventos nativos, streaming, cobertura semántica general, CUA con
efectos, todas las modalidades Magic Pen, conectores restantes, Forgotten Work
general, Autopilot, M15, Evolution general, Android físico, ocho horas, el bloqueo
de retorno de foco y la aceptación final integrada. El alcance original se conserva.
