# Baseline review — registro de D-1

**Decisión D-1:** resuelta por el propietario el 2026-12-11 — OPCIÓN A: modificación controlada de superficies visuales protegidas y actualización de `mobile/design-baseline.json` bajo 12 condiciones. La autorización es de alcance, no de procedimiento.

Estado inicial (F0): `mobile/design-baseline.json` **sin modificar** (id `axx-approved-20261029`). Ningún hash sustituido por adelantado; ninguna validación desactivada.

Máquina de estados por archivo (ninguno saltable): `PENDING` → `IMPLEMENTED` → `VERIFIED_FUNCTIONAL` → `VERIFIED_VISUAL` → `DOCUMENTED` → `REBASELINED`. Solo `REBASELINED` escribe el hash.

| Archivo | Hash original (SHA-256) | Estado | Hash candidato (no aplicado) | Motivo / evidencia |
|---|---|---|---|---|
| `1.AXX/Axx.html#inline-styles` | `bc43214d0d212d5ed6b87ad05642156182393d3e5964d30d02d82986133e7aa1` | `REBASELINED` | `a6bb7d41c10c536b8e9276d7832449044fabffee93d3a9ad29a8f70858051e28` | D-1 Option A (2026-12-11): extracción de `<style>` inline a hojas por capas `@layer` (`1.AXX/styles/layers.css` + tokens/layout/components/material-fallback/motion/utilities) y reducción de `!important`. Referencias: AXX Graphics Standard 1.0, OMOX/PRYDA, Apple HIG, QuickLiquid 0.2.0. Evidencia antes/después: `docs/design-system/evidence/F2/{before,after,noimp,noimp2}` y `docs/design-system/evidence/F7/design-lab.png` + `GUI-F5-F14-20261211-172507.json`. Pruebas funcionales y visuales: `test-graphics-perf.cjs` (4/4), `verify-graphics-evolution-f5-f14.py` (PASS), `validate_companion.py` (PASS). Impacto Companion: cero cambios en las otras 9 superficies protegidas ni en `/v1`. |
| `mobile/client.html#home` | `a169345946c4012860e7e14dc804d5474cf1420e63b864159415f544d0d93eb4` | `PENDING` | — | — |
| `mobile/css/live-client.css` | `7c8cfb08c1cd3a43a8ee232ab5dbdf7a9b26ae9f03b3647553febce874f5c9ed` | `PENDING` | — | — |
| `mobile/css/remote-control.css` | `f0dfc5ab87abab55f3af202faae238a7e50602d20f3efe9c7ee9f33d53303eac` | `PENDING` | — | — |
| `mobile/js/display.js` | `92164b6865dd0fcf0649d54e1e4f028f575276375c8ba3a39fe4ae9bc03f8abc` | `PENDING` | — | — |
| `mobile/js/avatar-renderer.js` | `1ca600123fc70740535679dfcb02664ad8fc48012e313dcf0e60271c98c64d46` | `PENDING` | — | — |
| `mobile/android/app/src/main/res/values/styles.xml` | `510791b095e832d9da1e96cbf10eaac56a663ef8d12dacb9d849c34325ae2a34` | `PENDING` | — | — |
| `1.AXX/scripts/chat-workspace.css` | `b390739c2df337bd10ccd47bc6451a11cb92d601ea6502e3c2c7fc5c924b7649` | `DOCUMENTED` | `921740fb6d55e0338073ad3650d6b8967f7328373cfff59939ef7f3c937fbc11` | D-1 Option A; el log recupera espacio legible en alturas pequeñas y consume tokens semánticos claros/oscuros. Evidencia V3 en `docs/design-system/evidence/V3/after/final-{dark,light}-surfaces/` y `1.AXX/evidence/interface-theme/{dark,light}-chat.png`; chat PASS 9/9, preferencias PASS con 11 paletas y revisión visual independiente PASS. El validador Companion sigue detectando la huella aprobada anterior; `mobile/design-baseline.json` permanece intacto hasta completar aceptación nativa. |
| `1.AXX/scripts/interface-theme.css` | `0c95c98eeaaee6e90cd742e9f6075e597716fadbf5d8b5489b51afd93a950c4b` | `DOCUMENTED` | `1ede0ae7bf2f541b469dace0f5615fff75b75c5a2518c70c05d71815f3d89ec8` | D-1 Option A; paleta mineral con 11 presets, roles danger/warning/success, controles tonales y estilos del canvas real. La cascada mantiene la jerarquía semántica común. Capturas claras/oscuras, pruebas de contraste/persistencia y revisión visual independiente PASS; no se cambia el hash protegido hasta completar los gates nativos pendientes. |
| `1.AXX/scripts/transfer.css` | `d256ae41b6b54db420b2927a760ed976623f9f60a4acb5115f2ee2a43f96335c` | `PENDING` | — | — |

Para cada archivo que llegue a `REBASELINED` se añadirá: archivo, hash anterior/nuevo, motivo, referencia visual, antes/después, pruebas funcionales y visuales, regresiones corregidas e impacto Companion.

No se toca un archivo protegido por obligación: `mobile/js/avatar-renderer.js` conserva identidad, geometría y calidad de render.

Los hashes candidatos de `chat-workspace.css` e `interface-theme.css` son evidencia de los bytes revisados, no una actualización de `mobile/design-baseline.json`. Ambos quedan en `DOCUMENTED`; pasan a `REBASELINED` solo cuando los gates críticos aplicables y la revisión visual por superficie estén completos.
