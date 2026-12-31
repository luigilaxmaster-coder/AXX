# AXX NIMBUS (Atmósfera)

Overlay atmosférico nativo para Windows: 20 escenas manuales y una automática que sigue el clima. Se controla desde el panel **Atmósfera** de Axx, el Notch y el chat. Empieza apagado.

## Piezas

| Ruta | Responsabilidad |
| --- | --- |
| `src-tauri/nimbus/src/domain.rs` | Ajustes validados, catálogo de escenas, línea de tiempo |
| `src-tauri/nimbus/src/world.rs` | Open-Meteo, viento, sol y luna, elección de escena |
| `src-tauri/nimbus/src/water.rs` | Gotas, película, fusión y balance de masa (paso fijo de 1/120 s) |
| `src-tauri/nimbus/src/stage.rs` | Viento común, rayos, salpicaduras, nieve posada |
| `src-tauri/nimbus/src/render.rs`, `render.hlsl` | D3D11 sobre DirectComposition, niveles de calidad |
| `src-tauri/nimbus/src/overlay.rs` | Ventana, monitores, bordes de ventanas, contexto del escritorio |
| `src-tauri/nimbus/src/player.rs` | Bucle de fotogramas y recuperación |
| `src-tauri/nimbus/src/service.rs` | **Única autoridad**: horario, cancelación, clima, estado, archivos |
| `src-tauri/src/atmosphere.rs` | Comandos Tauri `nimbus_*` y evento `axx-nimbus` |
| `1.AXX/scripts/nimbus.js` | Panel, comandos de chat, sonido y voz opcionales |

No añade dependencias de terceros: usa el crate `windows` que Axx ya tenía. Los sombreadores se compilan a bytecode durante el build.

## Decisiones

- **D3D11 y no wgpu.** Da alfa premultiplicado por DirectComposition con las bibliotecas que ya están en Axx y sin su peso.
- **Una ventana por escena.** Se crea al empezar y se destruye al terminar: en reposo no hay ventana ni presentaciones. La GPU se libera a los 60 s.
- **`NonRudeHWND`.** Sin esa propiedad, Windows toma el overlay por una aplicación a pantalla completa y silencia las notificaciones del usuario.
- **Movimiento por refrescos enteros.** La simulación avanza múltiplos exactos del refresco, no el tiempo irregular en que despierta el hilo.
- **`stop` no espera a nadie.** Atenúa la ventana desde el hilo que lo pide y la oculta a los 45 ms aunque el dibujante esté atascado.
- **El clima no se inventa.** Un dato ausente es ausente, uno antiguo no lanza escenas y no hay granizo, vórtices, polvo ni auroras deducidos del viento.

## Privacidad

- Al proveedor solo le llegan las coordenadas de la ciudad elegida, con dos decimales, y el texto que se busca. No se detecta la ubicación.
- La refracción real captura el monitor con Windows Graphics Capture, solo si se activa y solo mientras hay agua en pantalla. Los fotogramas no salen de la GPU.
- De las ventanas se usan rectángulo y orden, nunca título ni contenido. El nombre del ejecutable activo se consulta solo si hay aplicaciones excluidas y no se guarda.
- Datos locales: `<datos de Axx>/nimbus/settings.json` y, si se activa, `history.json`.

## Datos y licencia

Open-Meteo, CC BY 4.0, con atribución en el panel. Su servicio gratuito es **solo para uso no comercial**: revisar el plan antes de distribuir Axx comercialmente. No hay integración con alertas oficiales.

## Límites conocidos

- Sin captura, la refracción es una aproximación; el overlay no puede leer lo que tiene debajo.
- «Todas las pantallas» usa una sola ventana sobre el escritorio virtual y sigue el ritmo de un monitor. No se ha probado con varios.
- No detecta reuniones: para eso están las aplicaciones excluidas.
- El sonido puede no arrancar solo tras reiniciar Axx hasta la primera interacción, por la política de WebView2.
- No hay atajo global propio para detener; se detiene desde el panel, el Notch o el chat.

## Volver atrás

Apagar **Activada** cierra la ventana, cancela lo pendiente y detiene las consultas. Para retirar el módulo, revertir sus commits; los ajustes de `nimbus/` no los lee nadie más. Unos ajustes ilegibles o de una versión futura se apartan como `settings.invalid-*.json` y Atmósfera empieza apagada.

## Herramientas

Desde `src-tauri/nimbus`:

```powershell
cargo test --release --lib
cargo run --release --example lab -- <carpeta> 1920x1080 1 rain:12 storm:12
cargo run --release --example desk -- run <informe.json> rain auto
```

`lab` dibuja fuera de pantalla con semilla fija. `desk` usa el escritorio real durante un minuto; solo inyecta clics en una ventana suya y si nadie ha tocado el equipo en 5 s.

Evidencia de aceptación: `evidence/nimbus/<commit>/acceptance-report.json`. Prueba del panel: `python 1.AXX/scripts/test-nimbus-ui.py`.
