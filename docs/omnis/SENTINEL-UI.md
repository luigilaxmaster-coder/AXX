# Sentinel: contrato y revisión visual

Petición: rediseño visual explícito del usuario en este chat, conservando identidad
AXX y una presentación nítida, minimalista y comprensible. Alcance: todo el flujo
Sentinel / Live Context, desde fuente y permisos hasta evidencia y respuesta.
No se renuevan hashes de `mobile/design-baseline.json` ni estilos compartidos.

## Composición

- **Barra de chat:** accesorio compacto con fuente, estado real, switch de uso,
  configuración y revocación directa. No introduce otra conversación.
- **Inspector:** ocupa el área de contenido del chat únicamente al configurarlo.
  Encabezado y pie persistentes; el cuerpo tiene su propio desplazamiento.
- **Fuente:** identidad de ventana, selector, actualización y cadencia. Ayuda
  precisa sobre alcance y duración, sin prometer FPS ni acceso global.
- **Permisos:** tres filas con título, explicación e interruptor alineado. El envío
  no activa retención implícitamente. El destinatario aparece al autorizar envío.
- **Evidencia:** estado, antigüedad y métricas reales; límites de cobertura visibles.
  IDs y procedencia de la última respuesta se consultan bajo Detalles técnicos.

La activación y la respuesta devuelven espacio a la conversación cerrando el
inspector. La revocación permanece disponible en la barra. Una autorización activa
muestra sus permisos concedidos en modo de lectura: no aparecen switches apagados
que contradigan el consentimiento vigente.

## Lenguaje visual

Se reutilizan `--surface`, `--field`, `--ink`, `--secondary`, `--line`, `--accent`,
`--accent-fill`, `--danger` y `--success` de los temas aprobados. Los selectores CSS
se limitan a `#sentinel-panel` y `#slc-inspector`. No se modifica el personaje 3D,
su material, cámara, renderizador ni el resto de herramientas.

Tipografía de sistema: Segoe UI Variable / Segoe UI. Títulos 24/19 px, cuerpo y
controles 12–13 px y metadatos 10–11 px, escalados por el entorno nativo existente.
Espaciado consistente, líneas discretas, esquinas 9–15 px y una sola familia de
iconos SVG de trazo. El azul identifica acción/selección; verde y ámbar acompañan
texto de estado. No hay gradientes decorativos, porcentajes de progreso inventados
ni vistas de pantalla simuladas.

## Estados y accesibilidad

| Estado | Presentación y comportamiento |
|---|---|
| Desactivado | Barra neutra; instalación no habilitada explicada en lenguaje de producto |
| Fuente sin elegir | Acción siguiente desactivada; motivo en el pie |
| Permisos incompletos | Activación bloqueada; switches independientes y destinatario explícito |
| Autorizado | Fuente visible, permisos de lectura y revocación inmediata |
| Observando/lista | Estado procedente del backend; contadores reales |
| Parcial/pausa/caducidad | Cobertura o indisponibilidad indicada; no se ofrece evidencia antigua |
| Error | Mensaje local asociado a la configuración; no se inventa éxito |

Tabs con `role=tablist/tab/tabpanel`, selección y tabindex coordinados. Flechas,
Home y End cambian la pestaña; Escape cierra y devuelve foco al control de origen.
Switches son inputs reales con `role=switch` y label asociado. Selección, foco y
estado no dependen solo del color. SVG decorativos están ocultos a lectores de
pantalla. Se respeta `prefers-reduced-motion`; no se descargan fuentes o assets.

## Verificación

`python 1.AXX/scripts/test-sentinel-ui.py -q` comprueba el controlador real con
fixtures explícitos de backend: permisos independientes, activación, revocación,
teclado, tema oscuro, restitución de conversación, IDs de la última respuesta y
contención geométrica a 1080×800, 700×640 y 390×640. Son tamaños de fixture,
no certificación física de teléfonos o hardware adicional.

`scripts/verify-omnis-native-host.py` repite el flujo en Tauri con IPC real,
ventanas WPF y modelo local. Genera capturas separadas de Fuente, Permisos,
Evidencia y conversación. Los recibos fijan el binario y la fuente utilizados.
La revisión visual es propia; no se presenta como revisión de Apple ni certificación
de accesibilidad externa. La aceptación física de voz y otros gates siguen aparte.
