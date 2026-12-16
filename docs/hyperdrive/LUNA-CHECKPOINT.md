# AXX LUNA — checkpoint de continuidad

## Base y entrega 0.29

- Rama `codex/axx-luna-convergence`, base `54f1ac7`. Correcciones de inferencia y escritura nativa en `27f95cd2d559863020d7778e74e6dad8d74e52db`.
- Checkout limpio de entrega `C:\Users\luigi\.codex\worktrees\axx-luna-release\axx2`. Companion PASS en `build/companion-validation.json`. Compilación e instalación verificadas en `build/release-0.29.0/`.
- Instalador SHA-256 `FFC0D5ACC48939C1CF59F771E939AB0EC150FE7BD6295D352CB7D4C186B27229`. EXE instalado SHA-256 `4A4356897C85BFD9C95828D2D37E059F29E71B3B0C9DB733D5D38018EA498C83`.
- Evaluación revisada para conservar la reserva del 30%, no repetir comparativas y evitar cerrar procesos ajenos. Se ejecuta desde una copia de las herramientas en `build/acceptance-tools/` del checkout de entrega. No equivale al evaluador histórico sin modificaciones.
- Primera ejecución FULL aislada sin proveedores configurados `build/omega3/runs/omega3-full-20261216-114547-2bad6f` del checkout de entrega. 9 PASS, 12 FAIL, 1 BLOCKED. AX Connect autenticado, ventana semanal 4% restante, reserva 30%. Sin inferencia AX Connect autorizada.
- Segunda ejecución FULL con perfiles existentes de Ollama Cloud en un directorio local privado aislado `build/private-acceptance-local/`. Resultado pendiente en `build/omega3/runs/omega3-full-20261216-114800-56c3ad`. No publicar ni copiar perfiles o credenciales.
- Conservar QUICK y CONNECT históricos como evidencia de sus revisiones respectivas. No se ha publicado 0.29. No promover con puertas bloqueadas.

## Spaces

- Implementación parcial en esta rama. Spaces personales persistentes, recursos de archivo, traspaso, equipos y misiones existentes, portal del Notch y contratos de navegador y Cua con aprobación y arrendamiento.
- Pruebas dirigidas 21 PASS y portal con backend de prueba PASS. Cua usa dobles de prueba, sin binario local verificado. Navegador Chromium probado localmente con admisión simulada. La integración nativa, vista en vivo, hosts remotos, carpetas y OMEGA IV siguen pendientes.
- Siguiente acción: revisar resultado FULL, registrar G0–G21 y reconciliar publicación. Continuar integración Spaces y validar fuente final con Companion antes de cualquier entrega.
