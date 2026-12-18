# Integración independiente de PROJECT PRESENCE

Base `4861d2b3d01c5aa9555cf945c6e6e1d750119186`. Rama `codex/presence-independent-audit`. Se continúa PROJECT INFINITY y PROJECT PRESENCE con sus autoridades y requisitos R01–R89.

## Estado de entrega

El incidente `Trojan:Win32/Bearfoos.A!ml` sigue sin resolución oficial. La observación independiente conserva diez detecciones históricas, acciones de remediación exitosas, `IsActive=false` y `DidThreatExecute=true`. Los ejecutables nativos instalados y de release no estaban disponibles. No se relanzaron muestras ni instaladores.

Se ejecutaron `Update-MpSignature` y `Start-MpScan -ScanType QuickScan` mediante los cmdlets oficiales. Ambos terminaron sin error. Defender informa inicio de análisis el 2026-12-18 a las 09:56:24 y fin a las 10:01:56, hora local. Las firmas observadas siguen en `1.467.57.0`. Esto no resuelve las detecciones históricas ni sustituye el análisis de las muestras.

El [expediente Microsoft](PRESENCE-MICROSOFT-SUBMISSION.md) está preparado y no enviado. No hay identificador de caso ni veredicto. No se alteraron preferencias de protección ni exclusiones, no se restauró cuarentena y no se compraron certificados.

## Correcciones revisadas

- [LIVE](PRESENCE-INDEPENDENT-LIVE.md) invalida ASR anterior a pausa o interrupción, vincula eventos de reproducción a su generación y conserva recibos de efectos verificados. Los controles que esperan al ejecutor usan una cola acotada por socket. La salida usa un escritor independiente para que un receptor lento no retenga el bloqueo global.
- [Autoridad](PRESENCE-INDEPENDENT-AUTHORITY.md) aplica los selectores positivos del perfil, rechaza delegaciones de una revisión o nivel anterior, limita el plazo original y restringe concesiones de captura a alcances representables. I4 requiere autorización efectiva. La promoción de aprendizaje exige elegibilidad vigente. P6 conserva la admisión de operaciones cubiertas sin una aceptación repetida.
- [Cadena de suministro](PRESENCE-INDEPENDENT-SUPPLY-CHAIN.md) incorpora los inputs Rust y requisitos omitidos, usa Cargo locked, exige fuentes limpias y vincula el ejecutable instalado a su prueba de bytes. El preflight consulta protección y amenazas activas. Su resultado no elimina el bloqueo operativo de este incidente pendiente.
- Autorizaciones usa los roles de color de AXX en ambos temas. Personal tiene prioridad visual. Una región desplazable conserva las secciones existentes y mantiene visible la detención global. Se corrigió el contraste del tema claro, los controles táctiles y el cierre local con Escape y retorno de foco. No se modificaron el avatar, los datos ni las preferencias del propietario.

## Evidencia independiente

Las pruebas inertes usan datos temporales y proveedores sustituidos. Las pruebas de transporte emplean sockets loopback y un ejecutor inerte. No acreditan latencia de acciones físicas, double-talk humano ni aceptación instalada de esta candidata.

| Evidencia | Ruta local |
| --- | --- |
| Colección original privada y hashes | `build/security-incident-independent/` |
| Análisis rápido posterior | `build/independent-post-quickscan.json` |
| Procesos auxiliares observados | `build/independent-sidecars.json` |
| Pruebas finales integradas | `build/independent-final-tests.log` |
| Fuente, audio y UI Freefall | `build/independent-ui-runtime.log` |
| Antes y después en mismo viewport | `build/presence-layout-before/`, `build/presence-layout-after/` |
| Layout final, teclado y temas | `build/presence-layout-acceptance/` |
| Compatibilidad Companion | `build/independent-companion-validation.json` |

La matriz canónica conserva sus 89 filas y referencias históricas. Se reabrieron los requisitos afectados por los contraejemplos y la indisponibilidad del producto instalado. Los recibos de builds anteriores pertenecen a sus hashes originales y no aceptan esta candidata.

## Continuación: integración de la convergencia y cierres

Trabajo recuperado del punto de interrupción y guardado en commits revisables (`f8b650ad`, `385740c9`). La convergencia de DeepSeek se integró hasta `bef4f0a0` mediante fusión (`40b0cc5e`); el único conflicto fue la matriz, resuelta conservando los estados reabiertos y añadiendo la evidencia nueva de fuente.

- **Live.** Un control WebSocket intercalado en un mensaje fragmentado descartaba los fragmentos y cerraba el socket con 1002; el estado de framing ahora persiste entre llamadas. Un trabajo ASR que esperaba en el executor único se descarta antes de llamar al motor cuando su request ya no es el vigente. El ASR se precalienta al iniciar audio y ambos workers se mantienen activos mientras una sesión escucha, evitando el arranque en frío de la primera frase que introducía la liberación por inactividad.
- **Permisos.** Regresiones independientes nuevas: cambiar el perfil activo invalida la concesión emitida para el perfil anterior en `evaluate`, `admit`, `allows` y `authorize_command`; la detención global seguida de reanudación deja el perfil `ACTIVE` sin re-conceder la conversación anterior.
- **MOSS y ASR.** Se conservan las correcciones de carreras de MOSS y se añaden pruebas de carreras para la liberación por inactividad de ASR de la convergencia: cancelación durante el arranque, admisión recién llegada y cierre con temporizador armado.
- **DOMPurify.** GHSA-hrxw-jjj6-2g2j (CVE-2026-144292) afecta a `< 3.5.0` y se corrige en `3.5.0`. El override y el lockfile estaban bien, pero Monaco 0.57.0 importa su propia copia 3.4.15 y el editor generado seguía con ella; `scripts/prepare-monaco.cjs` ahora resuelve ese módulo a la versión fijada y elimina salidas de builds anteriores. Monaco no usa `SAFE_FOR_TEMPLATES` ni `IN_PLACE`, por lo que el aviso no es aplicable a esa superficie; la copia obsoleta queda retirada igualmente.

| Evidencia | Resultado | Ruta local |
| --- | --- | --- |
| Batería integrada de fuente | 185 pruebas OK | `build/integrated-tests-01.log` |
| Framing y Live | 57 pruebas OK | `build/independent-framing.log` |
| Autoridad independiente | 13 pruebas OK | `backend/tests/test_presence_independent_authority.py` |
| ASR/MOSS/Live tras precalentamiento | 118 pruebas OK | `build/independent-asr-warm.log` |
| Descarte de ASR obsoleto | 104 pruebas OK | `build/independent-asr-stale.log` |
| DOMPurify y editor generado | 2 pruebas OK; Code Studio/LSP 11 OK | `scripts/test_sanitizer.py`, `build/independent-code-studio.log` |
| Entrega y preflight | 29 + 6 + 3 pruebas OK; `release.py check` PASS | `scripts/test_release.py`, `test_windows_security_preflight.py`, `test_security_bearfoos_audit.py` |
| UI de dictado y voz (renderer fuente, Chromium local) | PASS en tres ejecuciones consecutivas (`exit=0`) | `build/independent-dictation-ui.log` |
| Compatibilidad Companion sobre la fuente integrada | PASS (incluye 89 pruebas de navegador y 8 del selector de archivos) | `build/independent-companion-validation-integrated.json`, `build/independent-companion-integrated.log` |
| Compilación Rust | No verificada de forma aislada: `cargo check --locked` falla en el script de build de Tauri porque `resources/_internal` solo existe tras empaquetar el backend con `scripts/build-windows.ps1`. No se observó un error de código Rust | `build/independent-cargo-check.log` |

Dos ejecuciones previas de la prueba de dictado agotaron sus tiempos de espera mientras `validate_companion.py` y `cargo check` ocupaban la CPU; con carga normal pasan tres veces seguidas. Se trata de una prueba sensible a la carga, no de una regresión confirmada.

Defender conserva protección activa, firmas `1.467.57.0`, una detección Bearfoos histórica sin amenaza activa y ningún `Axx.exe` instalado. No hay veredicto de Microsoft. La compilación, instalación, relanzamiento, aceptación nativa, rendimiento, grabación, Companion físico, OMEGA y Orbit de esta candidata quedan pendientes de esa resolución.

## Coordinación y límites

El checkout de convergencia mantiene cambios activos de voz/MOSS, Evolution Center y herramientas de auditoría local. No se escribieron sus archivos ni se incorporó su árbol sin commit. El worktree independiente está enlazado a este chat. Revisar los próximos commits de convergencia mediante diff y pruebas, con un único responsable de la futura versión y entrega.

Se observaron ocho procesos `ai-memory.exe` del checkout de convergencia cuyos PID padre ya no estaban presentes. Se conservaron identidades y consumo en evidencia privada. No se terminaron procesos ajenos. El snapshot de conexiones no acredita su actividad histórica. Su hash coincide con el manifiesto local según la revisión de suministro, lo que no constituye un veredicto antimalware.

Quedan pendientes la resolución Microsoft, la revisión de los cambios aún no confirmados de DeepSeek, una compilación de la fuente integrada y su instalación. También quedan pendientes las pruebas nativas, rendimiento real, grabación instalada nueva, Companion físico, OMEGA IV/V y Orbit de esa versión. El perfil real PERSONAL conserva su aceptación pendiente y la reserva AX Connect del 30 %. Esta pasada no consume inferencias de proveedor.

Las limitaciones estructurales de Nexus, persistencia del aprendizaje, contabilidad acumulada y revocación durante efectos físicos se conservan en el informe de autoridad. No se atribuye aceptación a capacidades revisadas únicamente mediante código o fixtures.
