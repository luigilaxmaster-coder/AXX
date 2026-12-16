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
- Browser Spaces añade perfiles dedicados, control aprobado y captura periódica del navegador aislado. Cerrar la vista conserva la sesión. La prueba Chromium y el contrato del portal pasaron en entorno controlado.
- Pruebas dirigidas 15 PASS, portal con backend de prueba PASS. Cua 0.76.3 verificado por SHA-256 y probado en Windows con ventana propia, aprobación, arrendamiento y archivo resultante (`build/spaces-cua-native.json`). Proyectos copiados con manifiesto y exclusiones.
- OMEGA IV ejecutado sobre `54f11d8de2b2b92eee544a279e107c78a8767419` en `build/omega4/runs/omega4-spaces-54f11d8/`. Chromium y Cua superaron sus pruebas nativas de entorno controlado. La concurrencia de doce misiones usa un motor de prueba. La matriz de 34 criterios registra 12 PARTIAL, 18 NOT_VERIFIED, 2 BLOCKED y 2 NOT_SUPPORTED.
- SHA-256 de `acceptance_spaces.json` `88DBB1FAF39898D63BD3080EC04FF8A7A92F6DF63B728703BA9A8812A2B6D90A`. Reporte HTML, resumen, manifiesto y hashes en la misma carpeta.
- Companion integrado PASS en `build/companion-validation.json`, SHA-256 `56A81BFAEBC680B9291992959A0CAC138596334ECA2B5ABE9E51153BE228109E`. 15 pruebas de contrato, 155 backend con una omitida, 89 navegador y 8 selector.
- No se instaló ni publicó Spaces. Persisten la cuota de AX Connect para G2, la aceptación de misiones reales en paralelo, el arrastre y visor gráfico nativos, y los entornos gráficos y remotos autorizados. La versión instalada corresponde a `ed12830`.
- Siguiente acción: completar adaptadores de escritorios y hosts compatibles y aceptación nativa integrada. Reanudar G2 con cuota autorizada antes de preparar la entrega. Evitar repetir la comparativa de modelos y el build 0.29 válido. No publicar con G2 bloqueada.

## Continuación del 16 de diciembre

- Fuente `3534a47ade8a1008f576d26a62d47520256a14e0`. Se añadieron límites de proveedor y memoria por Space, selección explícita de Acts y contexto de navegador opcional. El portal ofrece vistas previas locales limitadas por tamaño y vinculadas al hash del recurso. El Notch recibe rutas mediante los eventos nativos de Tauri. El arrastre físico aún requiere aceptación del binario.
- Companion PASS en `build/companion-validation-dcb8354.json` con SHA-256 `4B4706BBAFF1CDBC273DCBE94BE6B8A29E64F799BC971762176AE0E7A248FBE9`. Los hashes de entrada del contrato siguen coincidiendo tras los cambios del portal. Pasaron 15 pruebas de contrato, 155 de backend con una omitida, 89 de navegador y 8 del selector.
- FORGE y PRISM completaron inferencia real en Ollama Cloud con 6,134 segundos de solapamiento. Las pruebas independientes verificaron código y geometría. Recibo `build/omega4/runs/omega4-cloud-fa02aba/cloud_missions.json` SHA-256 `5711D2E866091EFA12680E5A02E096EC70B0B0BA1AF80415AA8B212797905EED`. Verificación `artifact-verification.json` SHA-256 `B0FBECC8076D6EBE5C2A2E9CF2494B80A712281C63514689F7118920DC62EC3A`.
- SCOUT falló antes de inferencia en esa revisión. La repetición dirigida en `19ad7d3` completó una misión real con fuentes y citas verificadas. Recibo `build/omega4/runs/omega4-cloud-scout-19ad7d3/cloud_missions.json` SHA-256 `3FE5454DE99428091F1FEE1E4005AF19C8181076B1E8CEA1BD32450AF7037B78`. Verificación SHA-256 `F9FDE3363C34924F5EAA4725A0808989DF53B8766A1E3CC2671303473B345FE2`. Son ejecuciones de revisiones diferentes del runtime de fuente. No acreditan aceptación del binario ni concurrencia real de los tres Acts.
- OMEGA IV `build/omega4/runs/omega4-spaces-3534a47/REPORT_SPACES.html` y `acceptance_spaces.json` SHA-256 `72A08D61EBA68B6B349A859800CFF92C9625730CB02D9DB38FD57378A9A52CC6`. Chromium y Cua pasaron en pruebas controladas. La matriz conserva 12 PARTIAL, 18 NOT_VERIFIED, 2 BLOCKED y 2 NOT_SUPPORTED. Las misiones de la prueba de doce Spaces usan un motor simulado.
- La inspección de Ubuntu 24.04 en WSL2 detectó WSLg con pantalla compartida y no encontró Xvfb, xpra, Xvnc, x11vnc, xterm ni openbox. No acredita un escritorio independiente. No se configuró un host remoto autorizado. No se consumió cuota AX Connect en estas pruebas.
- La instalación 0.29 permanece en `ed12830`, con G2 bloqueada en el último FULL. No se publicó 0.29 ni se instaló Spaces. Quedan la aceptación física del binario, G2 con cuota autorizada, hosts gráficos y remotos compatibles, y aceptación conjunta de los proveedores y Spaces. Conservar las evidencias históricas y evitar repetir builds válidos.
