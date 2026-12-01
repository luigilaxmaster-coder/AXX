# Letras sincronizadas, colores por agente y widgets de Agentes/Chat — 2026-11-30

Base: `10292f1` (0.23.10). Incremento sobre el Notch existente: no cambia el avatar 3D, sus formas/materiales, los controles de reproducción, el transporte de chat, las aprobaciones ni los permisos. El punto de partida fue el trabajo sin commitear de la rama `codex/lyrics-agent-widgets` (servicio de letras, UI de letras, editor de widgets y lectura de línea de tiempo en Rust), que se integró aquí, se corrigió y se verificó.

## Comportamiento

### Letra bajo la música
- Al pasar el cursor por el Notch con música activa (*peek*) o al abrir **Música**, la tarjeta se despliega hacia abajo y muestra la letra bajo el reproductor. La línea actual se resalta, la anterior y la siguiente quedan atenuadas.
- **Ampliar** agranda la zona de letra; al desplazarla a mano el seguimiento automático se pausa y aparece **Volver a la línea actual**. Doble clic en una línea salta a ese momento si el reproductor permite *seek* (descontando el ajuste).
- **Opciones de letra**: búsqueda automática (activar/desactivar), ajuste de sincronización de −5 a +5 s (se guarda), corrección manual de título/artista y **Volver a buscar**.
- Estados explícitos, sin letras inventadas: *Buscando…*, *Letra en tiempo real*, *Letra disponible sin tiempos*, *Pista instrumental*, *No hay una letra que coincida*, *Falta el artista o el título*, *No se pudo conectar con LRCLIB*, *Esperando al servicio*, *Letra oculta por privacidad*, *Letras automáticas desactivadas*.
- Tamaños: *peek* 416×312, Música expandida 440×490 (bloque acotado, nunca un panel completo).

### Agentes y Chat
- Un color por agente en todo el Notch: **Codex verde `#10A37F`**, **Claude terracota `#D97757`**, **Antigravity azul `#4285F4`**. Se aplican a la tarjeta de plan, su punto, las barras de cuota, la pestaña del agente en Chat, el borde del compositor, el botón *Enviar* y el enlace *Abrir chat*. El texto pequeño usa una variante más clara (`--agent-text`) para mantener contraste sobre fondo oscuro; el tema *paper* la oscurece.
- Agentes: titular compacto, tarjetas por agente con plan, estado, cuotas (solo en la tarjeta elegida) y acciones. Chat: pestañas de agente con punto de color, bloque de destino/permisos, compositor, plan, opciones y editor de widgets.
- **Personalizar widgets** (en Agentes y en Chat): densidad cómoda/compacta, mostrar/ocultar el widget del plan, mostrar la presentación, plan antes o después de la conversación, color de cada agente (verde, terracota, azul, violeta, ámbar, cian) y orden de los agentes (*Subir*, con el foco conservado). **Restablecer diseño de agentes** vuelve a los valores por defecto. Es solo presentación: no toca sesiones, borradores ni permisos.
- Preferencias en `axx.notch.agent-widgets.v1` (límite 8 000 caracteres). Un valor corrupto, hostil (`__proto__`, ids repetidos, colores desconocidos) o demasiado grande cae a los valores por defecto sin error.

## Arquitectura de las letras

```text
Windows SMTC ─► system_media.rs (posición anclada a LastUpdatedTime, ritmo, álbum)
              ─► system_media_status ─► native-music.js ─► notch-projections.js (mediaMeta: título, artista, álbum, duración, tiempo)
                                                         ─► music-lyrics.js ──POST /axx-api/media/lyrics──► backend/media_lyrics.py ──► https://lrclib.net/api/get
```

- **Posición**: Rust avanza la posición desde `LastUpdatedTime` (solo si suena, ritmo 0–8, reloj sano, ≤ 1 h) y la limita a la duración; los reproductores que no refrescan su línea de tiempo no se extrapolan sin sentido.
- **Reloj propio de 100 ms** (`music-lyrics.js`): el Notch publica una proyección por segundo, pero las líneas cambian en instantes arbitrarios. Mientras la tarjeta es visible, la letra interpola desde la última posición real (confiada hasta 2,5 s sin sondeo, a ritmo de reproducción) y se detiene en pausa. Se para solo al ocultarse la tarjeta o la ventana.
- **Antirrebote**: una canción nueva espera 550 ms antes de consultar; cambiar de canción cancela la consulta anterior (`AbortController` + época). Nada se consulta con la tarjeta cerrada.
- **Servicio** (`backend/media_lyrics.py`): solo título, artista, álbum y duración (≤ 300 caracteres, sin controles, duración 0–3600 s). Exige coincidencia exacta de título y artista y duración a ±2 s: otra versión se rechaza (*missing*) en vez de animar una letra plausible pero equivocada. Respuesta ≤ 512 KiB, JSON, sin seguir redirecciones, 10 s de espera, un máximo de 4 000 líneas LRC con `[offset:]`. Caché en memoria de 64 entradas (6 h para letras, 5 min para ausencias), una petición por segundo, 2 en vuelo y enfriamiento con `Retry-After` (30–3 600 s). Sin disco, sin cuenta y sin audio.
- **Ruta** `POST /axx-api/media/lyrics`: solo canal de escritorio (no figura en `SCOPED_ROUTES`, así que el teléfono y Telegram no pueden usarla).

## Privacidad
- LRCLIB (servicio de terceros) recibe título, artista, álbum y duración **solo mientras la tarjeta de música está visible y la búsqueda automática está activada**. Está activada por defecto; se desactiva en *Opciones de letra* y el interruptor se guarda.
- Con la cortina **Ocultar datos sensibles** del Notch no se consulta nada y la letra se oculta.
- La letra no se guarda en disco ni se envía al teléfono.

## Cambios respecto al borrador recibido
1. **Colores**: el borrador usaba tonos pastel y, por defecto de CSS, verde para todos; el tema *paper* oscurecía una variable inexistente (`--agent-accent-base`) y dejaba todos los agentes en verde. Ahora hay una sola paleta canónica (la del backend del teléfono, `backend/mobile/widgets.py`), una regla CSS por agente y `--agent-text` para el contraste.
2. **Reloj de letras**: se añadió el reloj de 100 ms; antes la línea solo cambiaba al llegar un sondeo (≈ 1 s) y una búsqueda en espera no se reanudaba con la música en pausa.
3. **Orden de carga**: `agent-widgets.js` se carga antes de `notch-chat.js`.
4. **Medidas**: *peek* 286 → 312 px (se recortaba la línea siguiente), Agentes 600 → 650 px, titular de Agentes más pequeño y espaciado del Chat ajustado (el editor de widgets quedaba oculto 11 px bajo la barra).
5. **Pruebas**: no había ninguna para letras, el servicio ni los widgets; la aserción de `test-notch-phase2.cjs` (“música compacta”) se actualizó a un límite explícito (≤ 500 px) y comprueba que la letra está montada.

## Límites
- Solo hay letra si LRCLIB tiene esa grabación; si no, se indica. Las letras sin tiempos se muestran sin seguimiento.
- Reproductores que no publican artista/título correctos a Windows requieren la corrección manual. Reproductores sin línea de tiempo no pueden sincronizarse.
- La pestaña Agentes con una tarjeta desplegada y datos de cuota puede requerir desplazamiento (≈ 80 px); el estado por defecto cabe sin scroll.
- Los colores personalizados son del Notch; el teléfono usa siempre la paleta canónica.
- No se ha instalado ni probado en un reproductor real de Windows: las pruebas de navegador usan un servicio de letras y un reproductor declarados como fixtures.

## Verificación

| Comprobación | Resultado |
| --- | --- |
| `python -m unittest backend.tests.test_media_lyrics -q` | 12 OK: LRC, validación, rechazo de otras grabaciones, caché, 404, enfriamiento, errores, redirecciones, URL fija |
| `node 1.AXX/scripts/notch/test-notch-lyrics.cjs` | PASS: 8 escenarios en el Notch real (metadatos exactos, línea actual, avance entre sondeos, pausa, ajuste, canción nueva, sin artista, letras inválidas, privacidad, desactivar, cerrar) |
| `node 1.AXX/scripts/notch/test-notch-agent-widgets.cjs` | PASS: colores en Agentes y Chat, edición, orden con foco, densidad, plan, restablecer, abrir chat, privacidad, datos corruptos |
| `cargo check` / `cargo test --lib system_media` (`src-tauri`) | OK; 2 pruebas, incluida `timeline_tracks_pause_rate_seek_and_invalid_clocks` |
| `test-notch-core`, `-obsidian`, `-personalization`, `-phase2`, `test-notch-docking`, `test-notch-chat-navigation`, `test-static-assets`, `test-mobile-pairing`, `test-mobile-media` | PASS |
| `test-notch-ui.cjs` | Falla por timeout en `onAvatarDragEnd` (línea 134), igual que sin estos cambios: fallo previo, sin corregir |
| `python scripts/validate_companion.py` sobre el código final | PASS (contrato, renderer, 4 grupos); el diseño protegido del teléfono no cambió |

```powershell
python -m unittest backend.tests.test_media_lyrics backend.mobile.tests.test_widgets -q
node 1.AXX/scripts/notch/test-notch-lyrics.cjs
node 1.AXX/scripts/notch/test-notch-agent-widgets.cjs
cargo test --manifest-path src-tauri/Cargo.toml --lib system_media
```

## Entrega pendiente (no realizada)
Este cambio toca el backend, el Notch y el binario Tauri; llega al PC solo con una versión de escritorio nueva: reconstruir el backend empaquetado y el ejecutable, instalar, verificar y probar en Windows con un reproductor real (por ejemplo, Spotify y un navegador, con y sin línea de tiempo), siguiendo `docs/RELEASING.md`. No se cambió la versión ni se publicó nada.
