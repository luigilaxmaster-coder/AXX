# 00 | Preparación y baseline (G0)

## Propósito y alcance
OMNIS es una extensión residente de AXX, no un sistema operativo nuevo. Entrega percepción ambiental, conversación contextual, seguimiento verificable de agentes, continuidad de misiones y evolución versionada. No confundir control de una app con control universal de Windows, ni observación con permiso de ejecución. La primera vertical debe funcionar sin CUA Cloud ni modelos nuevos.

## Revisión anclada
Árbol AXX main consultado: `10292f1583be1e4a7e8f56390fd5132077508ab8`; README documenta 0.23.10. CUA main consultado: `6dd427892a9e716efb8efb7fe270ab9fed92f700`. No se afirma auditoría de cada línea. Documentación histórica de anticipación contiene evidencia de 0.22.x: no extrapolar al instalador 0.23.10. G0 debe fijar los SHA efectivamente usados y comprobar la diferencia con estas referencias.

| Módulo existente | Acción de G0 |
|---|---|
| backend/computer_use.py, computer_vision.py | Inventariar captura, sesión, TTL, límites y herramientas del proveedor |
| backend/actions/{executor,desktop_input,desktop_observation,visual_grounding,browser_bridge}.py | Encontrar puntos únicos de admisión, input, observación y verificación |
| backend/anticipation.py, action_learning.py, goal_contract.py | Revisar perfiles, presupuestos, gates M1–M12/M15 y progreso por criterio |
| backend/memory/task_memory.py, procedural_memory.py, skill_memory.py | Conservar ámbitos, generaciones, procedencia y olvido |
| backend/agents/{task_graph,act_computer,act_inference}.py | Revisar DAG, leases, verificación, límites, modelo por ACT |
| backend/connect/{codex_project,claude_project,antigravity_transport,session_transport,service}.py | Inventariar eventos y límites reales de sesión, aprobación y cancelación |
| backend/mcp_host/ | Revisar catálogo, subprocess stdio, schemas, worker, cancelación |
| backend/capability_workshop.py | Revisiones, validación, ensayo, aprobación, activación y rollback |
| backend/magic_pen.py, 1.AXX/scripts/magic-pen.js | Guías, señalamiento, selección, diagramas y render existente |
| backend/screen_recording.py, backend/mobile/ | Separar grabación de percepción; pairing, broker, sincronización |
| 1.AXX/scripts/workspaces/, src-tauri/ (confirmar raíz) | Revisar stages, WebView2, overlay, captura y permisos nativos |

## Preparar rama sin afectar cambios
PowerShell desde la raíz real. Comandos de inspección:
```powershell
git status --short
git rev-parse --show-toplevel
git rev-parse HEAD
git branch --show-current
git worktree list
git remote -v
python --version
node --version
cargo --version
Get-ComputerInfo | Select-Object WindowsProductName,OsVersion,OsBuildNumber,CsTotalPhysicalMemory
Get-CimInstance Win32_VideoController | Select-Object Name,DriverVersion
```
No guardar URL con tokens, rutas personales ni seriales en informes publicados. Si el árbol tiene cambios, no stash/reset/clean. Crear worktree desde SHA confirmado, sin incorporar cambios locales no comprometidos; registrar exclusiones y solicitar revisión si son imprescindibles. Ejemplo (ruta y rama nuevas): `git worktree add -b feat/omnis-g0 ../AXX-omnis HEAD`. No ejecutar si ya existe esa ruta/rama. Revisar AGENTS.md y scripts de build antes de actuar.

## Dependencias
- Usar lockfiles y versiones del repo, entorno Python aislado y toolchain Rust existente. No actualizar todo por conveniencia.
- CUA Driver: descarga oficial fijada a release/commit, hash calculado y comparado con digest confiable si existe, firma si disponible; si no hay cadena de confianza suficiente, compilar desde fuente revisada o dejar desactivado. No ejecutar instaladores por tubería remota ni configurar MCP globalmente.
- CUA SDK y Bench son opcionales, en entorno independiente (Bench documenta Python 3.12/3.13 + uv). QEMU/WHPX solo tras diagnóstico; Lume es Apple Silicon. No mezclar dependencias del instalador base con experimentos.
- Windows Graphics Capture/DXGI y UIA: validar versión Windows, sesión interactiva, DPI, permisos, capturas protegidas y drivers. No elevar privilegios para capturar.
- OCR local existente primero; ONNX/OpenCV y CUA-S1 solo si una medición justifica su inclusión. No descargar pesos sin permiso. Validar licencia y formato seguro.

## Baseline reproducible
Medir 3 repeticiones por escenario (mínimo exploratorio), mismo commit, modelo, perfil, resolución y hardware: inicio frío/caliente, reposo 10 min, trabajo normal 30 min, 2 agentes 30 min, guía visual, grabación, chat/voz, móvil, 2 monitores a DPI distintos. Guardar CPU (porcentaje de capacidad total del host), private working set, GPU/VRAM, P50/P95 de latencia, cantidad de inferencias, tokens/coste reportados o desconocidos, tamaño SQLite y fallos. Diferenciar proceso AXX y subprocess. Comparar con flags apagados y encendidos. Documentar herramientas de medición y carga de fondo.

## Salida G0
`build/omnis/g0/`: inventario, SHA/lockfiles, matriz de soporte, ADR, baseline, comandos ejecutados y códigos de salida, lista de pruebas existentes, riesgos y plan de primer incremento. No guardar secretos, frames ni chat en Git. Si Windows real o cliente externo no está disponible, registrar BLOCKED_NATIVE y no aprobar su gate.
