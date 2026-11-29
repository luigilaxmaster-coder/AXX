# Música y continuidad — 0.23.6

## Interacción

Música abre una sola vista del notch (420 × 282 px antes del escalado personalizable). El título es la pista real. Los controles permanecen en compacto y vista rápida; en expandido se integran en el reproductor. No se añade otra instancia multimedia.

«Mover» recoge esa vista en un controlador de 356 px. Se arrastra desde su cabecera; las flechas lo desplazan 8 px, o 32 con Mayúsculas. «Recoger» cierra la presentación y conserva el audio. Expandir el notch recoge también el controlador para evitar paneles duplicados. Reproductores contiene selección automática, sesiones Windows y archivos de AXX; Añadir canciones reutiliza el selector y la biblioteca existentes.

## Autoridad y límites

- Windows SMTC proporciona metadatos, capacidades y órdenes de transporte. Se ofrece únicamente lo que la sesión permite.
- Para aplicaciones sin transporte, Core Audio enumera sesiones de salida compartida y permite silenciar/reactivar esa sesión. El texto lo diferencia de pausar. No cambia el volumen global.
- `NativeMusic` actualiza `MediaHub16`; `notch-projections` solo proyecta ese estado. Las órdenes se vinculan al ID mostrado y rechazan controles obsoletos, caducados o duplicados mientras hay una orden pendiente.
- La selección automática prioriza reproducción actual; una selección explícita nunca salta silenciosamente a otra app cuando desaparece.
- Las entradas app, Companion y Flow delegan en `notch.openMusic`. El panel existente se reutiliza exclusivamente como host del controlador pequeño. Las otras funciones conservan sus rutas y autoridades.
- La navegación no borra borradores, preferencias, archivos ni credenciales. Tampoco detiene una reproducción local al volver a abrir Música. Cambiar de fuente utiliza el comportamiento explícito existente de MediaHub16.
- Al terminar la carga inicial de los chats se conserva cualquier edición ya escrita, incluso vacía, en lugar de reemplazarla por el borrador del servidor. `test-chat-workspace.cjs` retrasa la migración para verificar esta carrera contra HTTP y SQLite reales; las selecciones posteriores conservan el comportamiento de cada conversación.
- La búsqueda de Claude Code admite instalaciones oficiales de usuario aunque el lanzador verificado tenga un PATH mínimo. No se leen secretos ni se ejecuta un shell para localizarla.

## Validación y entrega

`test-system-music.cjs` verifica las tres fases, cambio de sesión, rutas compartidas, arrastre real, recogida, conservación del borrador y fallback de silencio con transporte controlado. `test-native-music.cjs` conserva la regresión de la interfaz anterior cuando el notch está deshabilitado. Se mantienen suites Core, UI, Phase II, Obsidian, Optical Glass, geometría y Quick Reply.

`scripts/verify-system-music-native.cjs` inicia el ejecutable empaquetado con perfil aislado y un reproductor Chromium propio. Comprueba postcondiciones reales de Windows, tres fases, arrastre y restauración del avatar. Recibo privado: `build/system-music-0.23.6/native/acceptance.json`. No certifica salida física de altavoces, cuentas Spotify ajenas ni todas las apps/DPI.

La entrega requiere además `release/build-result.json`, `release/installed-runtime.json` y `companion-validation.json` bajo `build/system-music-0.23.6`. El estado final de publicación depende de esos recibos y del digest confirmado por GitHub; este documento no sustituye los recibos. Android mantiene su versión. `/v1`, pairing y baseline protegido se conservan.

La actualización usa el instalador existente con conservación de datos. Una reversión requiere reinstalar el binario anterior; no se elimina AppData ni se migra destructivamente el estado.
