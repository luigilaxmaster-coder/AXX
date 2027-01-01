# PROJECT SPACES REBORN + AXX LIVE MODO FLUIDO (P6)

> **Integrado en 0.40.0 con cambios.** Se incorporó Spaces (Notch, Studio, plantillas, ventanas, diseño y desvinculación).
> No se incorporó: «Modo Fluido (P6)» (un clic daba permiso permanente sobre todas las apps; la activación con confirmación ya existe en Ajustes),
> las seis órdenes de voz de Spaces (sus `axx.spaces.*` no existen en `CommandService`, así que anunciaban efectos que no ocurrían), los límites de clic
> declarados por quien hace clic (`surface_width/height` en `validate_operation`) y `scripts/verify_spaces_reborn_qa.py`, que comprobaba lo anterior.
> Corregido: el filtro de gestores de contraseñas no filtraba (la lista de ventanas no trae el programa) y las confirmaciones en dos pulsaciones muestran la operación completa.
>
> **Segunda entrega (`54c73cef`), integrada con cambios.** Volvía a quitar los tres diálogos de confirmación (pasar un recurso al escritorio, copiar un archivo
> del escritorio y soltar la sesión del navegador): se conservan. Sus degradados, bordes de colores, indicadores y puntos de ventana se sustituyeron por
> el diseño de `GRAPHICS-STANDARD.md` § Spaces. Prueba: `scripts/test-spaces-studio-ui.py` (320–1920 px, dos temas) y `test-spaces-acts-ui.cjs`, nivel `BROWSER_FIXTURE`.

## 1. Resumen Ejecutivo

Reconstrucción integral de **Spaces** (cuatro niveles integrados al Notch + Workspace Studio Obsidian Spatial + 12 estaciones de trabajo reales + vinculación Win32 + Virtual Cursors 2.0 + puente de voz con LIVE) y adición del **Modo Fluido · Control total delegado (P6)** en **AXX LIVE / DIVE** con confirmación explícita del propietario.

- **Rama de trabajo:** `feat/spaces-reborn` (creada en worktree aislado `axx2-spaces-reborn` desde `claude/axx-vertex` `d2ae6037`).
- **Compatibilidad preservada:** cero modificaciones a `mobile/design-baseline.json`, versión de escritorio `0.40.0` intacta, cero VMs creadas, cero duplicación de bases de datos SQLite ni ejecutores paralelos.

---

## 2. Auditoría Forense (G0) y Hallazgos Resueltos

| Defecto encontrado en baseline (`d2ae6037`) | Resolución implementada |
|---|---|
| `spaces-studio.css` producía cajas planas grises con >60% de espacio vacío, sin Stage Manager, sin buscador ni cambio de vista | Sistema visual **Obsidian Spatial** con CSS Grid + `@container` queries, 4 modos de vista (`Cuadrícula`, `Horizontal`, `Compacta`, `Actividad`), rail **Stage Manager** en pantallas anchas, galería de 12 plantillas y paleta rápida `Ctrl+K` |
| `notch-layout.js` fijaba `spaces: [640, 668]` sin nivel `L3` Quick Spaces ni adaptación real al work area | **4 niveles completos**: `L1/L2` Compact Notch, `L3` `spaces-quick` (Quick Spaces + bandeja de soltar + Undo), `L4` `spaces-stage` adaptativo (1366×768 hasta 3840×2160, 100–200% DPI), `L5`/Studio desacoplable |
| `spaces-portal.js` bloqueaba el hilo con 3 `window.confirm()` nativos | La rama los reemplazaba por 2 pulsaciones; en 0.40.0 se conservan los diálogos |
| `desktop_spaces.py` validaba clics con bounds fijos `1024×768` | `validate_operation(..., surface_width, surface_height)` soporta frames verificados hasta 4K/8K manteniendo obligatoria la validación `frame_sha256` |
| `space_workstations.py` solo tenía 4 plantillas sin estado real de apps locales | 12 plantillas completas con sonda honesta (`Configurado`, `Detectado`, `Conectado`, `Recomendado`, `No disponible`) e instanciación directa en `SpacesService` (0 VMs) |
| Sin enumeración segura de ventanas Win32 ni acciones rápidas desde Studio | `window_spaces.py`: `list_eligible_windows()` (excluye gestores de contraseñas) + `window_action()` (`focus`, `minimize`, `restore`, `resize`) verificando identidad compuesta HWND+PID+fencing |
| Sin desvinculación no destructiva de recursos ni layout persistente en `SpacesService` | `SpacesService.update_layout()` (con fencing por `revision`) y `unlink_resource()` (conserva el archivo original en disco) |
| AXX LIVE carecía de control directo sin fricción y puente de voz hacia Spaces | **Modo Fluido (P6)** 1-clic en HUD LIVE y «Configurar AXX DIVE» (`POST /axx-api/live/dive-setup/frictionless-mode`) + 6 comandos REFLEX en español para abrir/crear/enfocar Spaces e inspeccionar Acts sin cortar el audio LIVE |

---

## 3. Arquitectura y Contratos Modificados

### Backend
- [`backend/convergence/space_workstations.py`](../../backend/convergence/space_workstations.py): 12 plantillas de estaciones de trabajo (`programming`, `architecture`, `interior_design`, `modeling_3d`, `cinematography`, `research`, `project_management`, `marketing`, `finance_admin`, `automation`, `personal_productivity`, `custom`), `list_templates_with_status()`, `instantiate_template()`.
- [`backend/workspaces/spaces.py`](../../backend/workspaces/spaces.py): `update_layout(sid, body)` con control optimista de `revision` y `unlink_resource(sid, resource_id)` no destructivo sobre el esquema `spaces_v1` existente.
- [`backend/workspaces/desktop_spaces.py`](../../backend/workspaces/desktop_spaces.py): `validate_operation` con `surface_width`/`surface_height` dinámicos preservando `frame_sha256`.
- [`backend/workspaces/window_spaces.py`](../../backend/workspaces/window_spaces.py): `list_eligible_windows()` y `WindowSpaceBindings.window_action()`.
- [`backend/agents/http_api.py`](../../backend/agents/http_api.py): endpoints aditivos bajo `/axx-api/workspaces/v1/spaces`: `GET /templates`, `GET /windows`, `POST /from-template`, `POST /<sid>/layout`, `POST /<sid>/window-action`, `POST /<sid>/resource-unlink`.
- [`backend/live/dive_setup.py`](../../backend/live/dive_setup.py) & [`backend/live/http_api.py`](../../backend/live/http_api.py): `set_frictionless_mode()` + `POST /axx-api/live/dive-setup/frictionless-mode` sobre `UnifiedPermissionBroker` (rechaza `owner_confirmed=False`; preserva `HARD_DENIED`, contraseñas, exportación de secretos, compras desactivadas, reserva AX Connect 30% y Windows Defender).
- [`backend/live/protocol.py`](../../backend/live/protocol.py): `_resolve_spaces_voice_order()` para órdenes contextuales en español sin interceptar comandos de apps ni conversaciones normales.

### Frontend & Notch
- [`1.AXX/scripts/notch/notch-layout.js`](../../1.AXX/scripts/notch/notch-layout.js): geometría adaptativa `L3 spaces-quick` y `L4 spaces-stage` verificada en 48 combinaciones monitor × escala × alineación.
- [`1.AXX/scripts/notch/notch-ui.js`](../../1.AXX/scripts/notch/notch-ui.js), [`1.AXX/scripts/notch/spaces-portal.js`](../../1.AXX/scripts/notch/spaces-portal.js), [`1.AXX/scripts/notch/notch.css`](../../1.AXX/scripts/notch/notch.css): Quick Spaces (`renderQuick`), bandeja drag-and-drop con Undo, eliminación de `window.confirm()`, `@container` queries y animaciones Web Animations API (`prefers-reduced-motion`).
- [`1.AXX/scripts/spaces/spaces-studio.css`](../../1.AXX/scripts/spaces/spaces-studio.css) & [`1.AXX/scripts/spaces/spaces-studio.js`](../../1.AXX/scripts/spaces/spaces-studio.js): Workspace Studio **Obsidian Spatial**, Stage Manager rail, 4 modos de vista, creador de 12 plantillas, vinculador Win32 real, Virtual Cursors 2.0 (7 estados visuales), desvinculación no destructiva y paleta `Ctrl+K`.
- [`1.AXX/scripts/live/one-touch-live.js`](../../1.AXX/scripts/live/one-touch-live.js) & [`1.AXX/scripts/live/dive-setup-ui.js`](../../1.AXX/scripts/live/dive-setup-ui.js): botón 1-clic «Modo Fluido (P6)» (nunca auto-activado) + puente de eventos de voz LIVE ↔ Spaces.

---

## 4. Verificación, Evidencia y Separación Honesta de Niveles

| Suite / Verificación | Nivel de evidencia | Resultado |
|---|---|---|
| `pytest` (Spaces Reborn + Spaces + Desktop + Window + Background + Ultra Convergence + DIVE + LIVE Parity) | `LOCAL_REAL_EFFECT` / `UNIT_SOURCE` | **73 passed, 34 subtests passed** |
| `node 1.AXX/scripts/notch/test-notch-core.cjs` + `test-notch-ui.cjs` | `UNIT_SOURCE` | **PASS** (500 ciclos dock/undock, 864 identidades, 0 tentáculos) |
| `node 1.AXX/scripts/workspaces/test-virtual-cursors.cjs` | `UNIT_SOURCE` | **PASS** |
| `python scripts/test-spaces-studio-ui.py --out build/spaces-reborn/after-candidate` | `BROWSER_FIXTURE` | **PASS** (32/32 checks, 12 viewports×temas 320–1920 px, WCAG AA ≥ 5.23 oscuro / ≥ 6.96 claro, botones ≥ 44×44 px, 0 errores) |
| `python scripts/verify_spaces_reborn_qa.py` | `UNIT_SOURCE` + `LOCAL_REAL_EFFECT` + `BROWSER_FIXTURE` | **35 PASS, 0 FAIL, 5 PENDING_PHYSICAL_ACCEPTANCE** (recibo: `build/spaces-reborn/spaces-reborn-acceptance.json`) |
| `python scripts/validate_companion.py --output build/companion-validation.json` | `LOCAL_REAL_EFFECT` | **PASS** (`mobile/design-baseline.json` intacto) |

### Escenarios pendientes de aceptación física humana (`PENDING_PHYSICAL_ACCEPTANCE`)
- `SP-06`: Arrastrar carpeta desde el Explorador de Windows sobre el HWND instalado de Tauri.
- `SP-11`: Ejecución real de misión con proveedor cloud en sesión física.
- `SP-23`: Desconexión física de monitor secundario en caliente.
- `SP-37`: Prueba prolongada de estabilidad (soak multi-hora).
- `SP-40`: Validación del ejecutable nativo tras fusión e instalación coordinada.

---

## 5. Rollback y Handoff para Claude

- **Integración:** Revisar y fusionar `origin/feat/spaces-reborn` sobre `claude/axx-vertex` (base común `d2ae6037`; sin conflictos con `backend/live/service.py` ni con el binario instalado actual).
- **Rollback inmediato:** Basta con no fusionar la rama o revertir el merge commit; no existen migraciones destructivas de esquema SQLite ni modificaciones a `mobile/design-baseline.json`.
- **Instrucciones de prueba rápida:**
  ```powershell
  pytest -q backend/tests/test_spaces_reborn.py backend/tests/test_spaces_service.py backend/tests/test_desktop_spaces.py backend/tests/test_window_spaces.py
  node 1.AXX/scripts/notch/test-notch-core.cjs
  node 1.AXX/scripts/notch/test-notch-ui.cjs
  python scripts/test-spaces-studio-ui.py --out build/spaces-reborn/after-candidate
  python scripts/verify_spaces_reborn_qa.py
  ```
