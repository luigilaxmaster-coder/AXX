# AXX LUNA — checkpoint de continuidad

## Base y entrega 0.29

- Rama `codex/axx-luna-convergence`, base `54f1ac7`. Correcciones iniciales `27f95cd`; revisión de ejecutable `ed128302fd6d6b7f543be1864cd03729937dd221`.
- Checkout limpio `C:\Users\luigi\.codex\worktrees\axx-luna-release\axx2`. Companion PASS en `build/companion-validation.json`. Build e instalación PASS en `build/release-0.29.0-ed12830/`.
- Instalador SHA-256 `6A05F98D437EEBE2110FE2413A27EF1D1AA3F0CBAF86DD4D52FB914F39C5A6EC`. EXE instalado SHA-256 `0B0EAC3590E2146C6E30A18200A3E88DB9E089EAFD03F8D97C3AC9A43E1366C8`.
- FULL `build/omega3/runs/omega3-full-20261216-122745-8e916d`: 21 PASS y G2 BLOCKED. AX Connect autenticado, 3% semanal restante, reserva intacta de 30%. No hubo inferencia AX Connect en esta ejecución. Los recibos CONNECT anteriores corresponden a revisiones diferentes.
- FULL registró 21.250 tokens, 18 llamadas, 7 operaciones sin LLM. G9 verificó Notepad real y la ventana de prueba. Grabación y reportes en la carpeta del run. SHA-256 de `acceptance_v3.json` `72BA961668E7DFA272D21F3CDD73D742EFE7C4B76AFB1FF9134E2D643713117E`.
- El evaluador fue revisado después de compilar para preservar cuota, identidad de procesos y credenciales temporales. Copia en `build/acceptance-tools/` del checkout de entrega. SHA-256 del runner `BF0739BDB8C45E6BDD3C568D522F7D5C57C0CE5929A76F60A0354DAC5DA3B4F1`, verificador `1A37E6E12F10ACD58BAF30633C14C0F73923F8400AEA7F0E63BFC9C577556B2C`.
- 0.29 no publicada. Reanudar G2 cuando exista cuota autorizada. Evitar comparativas redundantes y preservar recibos históricos. Las grabaciones y configuraciones locales pueden contener datos privados y no deben publicarse indiscriminadamente.

## Spaces

- Implementación parcial en esta rama. Spaces personales persistentes, recursos de archivo, traspaso, equipos y misiones existentes, portal del Notch y contratos de navegador y Cua con aprobación y arrendamiento.
- Pruebas dirigidas 14 PASS, portal con backend de prueba PASS. Cua 0.76.3 verificado por SHA-256 y probado en Windows con ventana propia, aprobación, arrendamiento y archivo resultante (`build/spaces-cua-native.json`). Proyectos copiados con manifiesto y exclusiones. El visor muestra actividad real. La vista gráfica de escritorio, hosts remotos, arrastre físico y aceptación integrada siguen pendientes.
- Siguiente acción: ejecutar `scripts/run-omega-v4.py` con navegador y Cua de prueba. Conservar el resultado parcial y validar la fuente integrada antes de preparar una entrega 0.30. No publicar con G2 bloqueada.
