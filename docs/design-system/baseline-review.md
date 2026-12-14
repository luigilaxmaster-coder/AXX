# Baseline review — registro de D-1

**Decisión D-1:** resuelta por el propietario el 2026-12-11 — OPCIÓN A: modificación controlada de superficies visuales protegidas y actualización de `mobile/design-baseline.json` bajo 12 condiciones. La autorización es de alcance, no de procedimiento.

Estado inicial (F0): `mobile/design-baseline.json` **sin modificar** (id `axx-approved-20261029`). Ningún hash sustituido por adelantado; ninguna validación desactivada.

Máquina de estados por archivo (ninguno saltable): `PENDING` → `IMPLEMENTED` → `VERIFIED_FUNCTIONAL` → `VERIFIED_VISUAL` → `DOCUMENTED` → `REBASELINED`. Solo `REBASELINED` escribe el hash.

| Archivo | Hash original (SHA-256) | Estado | SHA-256 revisado (LF) | Motivo / evidencia |
|---|---|---|---|---|
| `1.AXX/Axx.html#inline-styles` | `bc43214d0d212d5ed6b87ad05642156182393d3e5964d30d02d82986133e7aa1` | `REBASELINED` | `a6bb7d41c10c536b8e9276d7832449044fabffee93d3a9ad29a8f70858051e28` | D-1 Option A (2026-12-11): extracción de `<style>` inline a hojas por capas `@layer` (`1.AXX/styles/layers.css` + tokens/layout/components/material-fallback/motion/utilities) y reducción de `!important`. Referencias: AXX Graphics Standard 1.0, OMOX/PRYDA, Apple HIG, QuickLiquid 0.2.0. Evidencia antes/después: `docs/design-system/evidence/F2/{before,after,noimp,noimp2}` y `docs/design-system/evidence/F7/design-lab.png` + `GUI-F5-F14-20261211-172507.json`. Pruebas funcionales y visuales: `test-graphics-perf.cjs` (4/4), `verify-graphics-evolution-f5-f14.py` (PASS), `validate_companion.py` (PASS). Impacto Companion: cero cambios en las otras 9 superficies protegidas ni en `/v1`. |
| `mobile/client.html#home` | `a169345946c4012860e7e14dc804d5474cf1420e63b864159415f544d0d93eb4` | `PENDING` | — | — |
| `mobile/css/live-client.css` | `7c8cfb08c1cd3a43a8ee232ab5dbdf7a9b26ae9f03b3647553febce874f5c9ed` | `REBASELINED` | `2e9eff399dfc20c5bc766792e646ecd0663a5350eb001fd920c88003717c9639` | Se separa el color de campos del tono original de opciones del avatar. Se conserva geometría y navegación. Comparar V6/before y V6/after de inicio, ajustes y chat. |
| `mobile/css/remote-control.css` | `f0dfc5ab87abab55f3af202faae238a7e50602d20f3efe9c7ee9f33d53303eac` | `REBASELINED` | `53ec74db6756fbf94211042014edb450f36a9e40dac4327a2dd619d89fd4dbff` | Los estados del teclado usan roles del tema. Se recuperaron las teclas de 64 px tras el fallo de texto ampliado. Comparar V6/before y V6/after de keyboard y pad. |
| `mobile/js/display.js` | `92164b6865dd0fcf0649d54e1e4f028f575276375c8ba3a39fe4ae9bc03f8abc` | `PENDING` | — | — |
| `mobile/js/avatar-renderer.js` | `1ca600123fc70740535679dfcb02664ad8fc48012e313dcf0e60271c98c64d46` | `PENDING` | — | — |
| `mobile/android/app/src/main/res/values/styles.xml` | `510791b095e832d9da1e96cbf10eaac56a663ef8d12dacb9d849c34325ae2a34` | `PENDING` | — | — |
| `1.AXX/scripts/chat-workspace.css` | `b390739c2df337bd10ccd47bc6451a11cb92d601ea6502e3c2c7fc5c924b7649` | `REBASELINED` | `68478a9e2f976d285af50489ab74c20b1b1e6a272da416ae98f7bb30640f3daa` | El historial conserva el espacio de lectura con altura reducida. Comparar V3/before/surfaces/chat y V3/after/final-{dark,light}-surfaces/chat. Pasaron los nueve casos de chat, incluidos borrador, envío y posición de lectura. |
| `1.AXX/scripts/interface-theme.css` | `0c95c98eeaaee6e90cd742e9f6075e597716fadbf5d8b5489b51afd93a950c4b` | `REBASELINED` | `2c9c174bc5a015937ddeed66f5f5e1ff806b7e97d8e646d6080bc22604c3dbc1` | Paletas y roles semánticos de controles, acciones de riesgo y visor. V3/comparison, V3/after/final-{dark,light}-surfaces y V5/verification. Persistencia, contraste y 11 paletas comprobadas. |
| `1.AXX/scripts/transfer.css` | `d256ae41b6b54db420b2927a760ed976623f9f60a4acb5115f2ee2a43f96335c` | `PENDING` | — | — |

Para cada archivo que llegue a `REBASELINED` se añadirá: archivo, hash anterior/nuevo, motivo, referencia visual, antes/después, pruebas funcionales y visuales, regresiones corregidas e impacto Companion.

No se toca un archivo protegido por obligación: `mobile/js/avatar-renderer.js` conserva identidad, geometría y calidad de render.

## Revisión de fuentes del 12 de diciembre de 2026

El propietario autorizó la renovación de las superficies existentes en claro y oscuro, incluidos chat, personalización y Companion. La revisión D-1 de estas cuatro hojas corresponde al contrato de fuentes de [COMPATIBILITY-PROTOCOL](../mobile/COMPATIBILITY-PROTOCOL.md). Las pruebas del equipo instalado y de Android se registran aparte en VE-08. La actualización de huellas de origen no acredita aceptación nativa ni publicación.

Se registraron las huellas anteriores, se implementaron los cambios y se verificaron primero los casos funcionales y después las capturas. El contrato calcula SHA-256 sobre UTF-8 con LF. Las huellas antiguamente anotadas para los candidatos de chat (`921740fb6d55e0338073ad3650d6b8967f7328373cfff59939ef7f3c937fbc11`) y tema (`1ede0ae7bf2f541b469dace0f5615fff75b75c5a2518c70c05d71815f3d89ec8`) corresponden a los mismos archivos con CRLF en Windows. Las comprobaciones de origen no cambian.

- V3 y V5. `node 1.AXX/scripts/test-chat-usability.cjs` pasó 9 casos. `node 1.AXX/scripts/test-interface-theme.cjs` pasó persistencia, contraste y movimiento de borde. Las [36 vistas oscuras](evidence/V3/dark-contact-sheet.jpg) y [36 claras](evidence/V3/light-contact-sheet.jpg) se reconstruyeron desde sus manifiestos distintos. Magic Pen solo muestra el contenedor y requiere aceptación aparte.
- V6. El [informe](evidence/V6/review.json) y los manifiestos antes, iteración y después documentan 89 pruebas Python, dos de Node, 120 casos de pantalla y 12 retratos. Los 44 estados finales no presentaron desbordamiento horizontal. En 20 muestras el contraste mínimo fue 5,28 a 1. Se conservaron el contrato /v1, la geometría del avatar y el código de gestos. No se alteran las otras seis huellas.
- La fuente de diseño es el contrato Fluid Expressive y la jerarquía tonal de ii-p3drovfx. Los controles de superficie y sus estados usan el tema local. Los cambios están acotados a la presentación. La revisión por archivo se documentó antes de registrar los nuevos valores. Para revertir esta actualización, restaurar conjuntamente el CSS revisado y la huella anterior en la tabla.

Validación integrada y aceptación física se registran en el checkpoint con sus resultados completos.
