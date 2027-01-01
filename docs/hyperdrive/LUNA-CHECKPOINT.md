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

## Continuación de escritorios y entrega

- Rama `codex/axx-luna-convergence`. Código hasta `745ac87`, con adaptadores WSL X11 y SSH fijado en `1fe32c5`, evidencia agregada en `983136f`, contrato del portal en `a6019bf` y grabación sintética en `037070f` y `bb41dce`. El visor permite clic, texto y teclas con aprobación. Los Acts reciben contexto de ventanas con consentimiento y producen archivos en su Space. Falta control gráfico autónomo del Act y aceptación nativa del visor instalado.
- WSL X11 y SSH de bucle local pasaron por CommandService y ActionExecutor, con lectura independiente del puntero y hashes de transferencia. Recibos `build/spaces-x11-1fe32c5.json` SHA-256 `9B604ABC1E5F52E5D8D4B33BCC9446DE09EEB7272865EEF8E90537B` y `build/spaces-ssh-1fe32c5.json` SHA-256 `4BEACCDF4D5801AB990E32760FC9D20EE913068FD9984E7D9881F97AE5541FE6`. El host SSH externo sigue sin verificar. El aislamiento gráfico no constituye una barrera de seguridad para código hostil.
- Grabación sintética muestreada `build/spaces-desktop-recording-037070f/desktop-fixture.mp4` SHA-256 `D9480BC2888FBC6003D54D87FDAF5B3D4DFDC271377A8877545715654EF24AA8`. Recibo `recording.json` SHA-256 `2AC5FB99150EA26AC59DE9BE2FCDB9C3FF887912D41F8E1DD63835A75E1C285C`. H.264, 1024 × 768, 4,04 s. No acredita vídeo continuo ni aceptación del binario.
- OMEGA IV `build/omega4/runs/omega4-spaces-983136f/REPORT_SPACES.html`, recibo `acceptance_spaces.json` SHA-256 `227D90262BC6F86E4B71B93920DA329ED7E17B4FEB925F975AC2E20DE60F98BA`. Matriz 15 PARTIAL, 18 NOT_VERIFIED, 1 BLOCKED. Doce Spaces con motor simulado. FORGE, PRISM y SCOUT cuentan con evidencias cloud históricas verificadas en revisiones distintas.
- Companion PASS `build/companion-validation.json` SHA-256 `D8908544F82037E8ECFE9A79203FF6B0499E70E2AE320D8F3EAFA624D3EE3EFF`, correspondiente a `1fe32c5` y entradas del contrato aún coincidentes. Recibo anterior conservado en `build/companion-validation-pre-1fe32c5.json`. Portal Chromium y pruebas dirigidas PASS.
- Consulta AX Connect de solo lectura al cierre encontró 70% restante en 300 minutos y 1% semanal. Reserva personal 30%. G2 sigue BLOCKED sin inferencia adicional. v0.29 instalada desde `ed12830`; no se publicó ni se instaló Spaces. No se modificó la versión de escritorio ni Android. No hay procesos de prueba activos conocidos.
- Próxima acción cuando exista cuota suficiente en ambas ventanas, validar únicamente G2 y las rutas afectadas, preservar los recibos válidos, completar la aceptación del binario y seguir `docs/RELEASING.md`. Completar control gráfico del Act, aceptación de misiones reales en paralelo y host externo autorizado antes de calificar Spaces como completo. No repetir comparación de modelos ni el build válido de 0.29. Mantener datos y versiones históricas.

## Continuación del 16 de diciembre

- Fuente `3534a47ade8a1008f576d26a62d47520256a14e0`. Se añadieron límites de proveedor y memoria por Space, selección explícita de Acts y contexto de navegador opcional. El portal ofrece vistas previas locales limitadas por tamaño y vinculadas al hash del recurso. El Notch recibe rutas mediante los eventos nativos de Tauri. El arrastre físico aún requiere aceptación del binario.
- Companion PASS en `build/companion-validation-dcb8354.json` con SHA-256 `4B4706BBAFF1CDBC273DCBE94BE6B8A29E64F799BC971762176AE0E7A248FBE9`. Los hashes de entrada del contrato siguen coincidiendo tras los cambios del portal. Pasaron 15 pruebas de contrato, 155 de backend con una omitida, 89 de navegador y 8 del selector.
- FORGE y PRISM completaron inferencia real en Ollama Cloud con 6,134 segundos de solapamiento. Las pruebas independientes verificaron código y geometría. Recibo `build/omega4/runs/omega4-cloud-fa02aba/cloud_missions.json` SHA-256 `5711D2E866091EFA12680E5A02E096EC70B0B0BA1AF80415AA8B212797905EED`. Verificación `artifact-verification.json` SHA-256 `B0FBECC8076D6EBE5C2A2E9CF2494B80A712281C63514689F7118920DC62EC3A`.
- SCOUT falló antes de inferencia en esa revisión. La repetición dirigida en `19ad7d3` completó una misión real con fuentes y citas verificadas. Recibo `build/omega4/runs/omega4-cloud-scout-19ad7d3/cloud_missions.json` SHA-256 `3FE5454DE99428091F1FEE1E4005AF19C8181076B1E8CEA1BD32450AF7037B78`. Verificación SHA-256 `F9FDE3363C34924F5EAA4725A0808989DF53B8766A1E3CC2671303473B345FE2`. Son ejecuciones de revisiones diferentes del runtime de fuente. No acreditan aceptación del binario ni concurrencia real de los tres Acts.
- OMEGA IV `build/omega4/runs/omega4-spaces-3534a47/REPORT_SPACES.html` y `acceptance_spaces.json` SHA-256 `72A08D61EBA68B6B349A859800CFF92C9625730CB02D9DB38FD57378A9A52CC6`. Chromium y Cua pasaron en pruebas controladas. La matriz conserva 12 PARTIAL, 18 NOT_VERIFIED, 2 BLOCKED y 2 NOT_SUPPORTED. Las misiones de la prueba de doce Spaces usan un motor simulado.
- La inspección de Ubuntu 24.04 en WSL2 detectó WSLg con pantalla compartida y no encontró Xvfb, xpra, Xvnc, x11vnc, xterm ni openbox. No acredita un escritorio independiente. No se configuró un host remoto autorizado. No se consumió cuota AX Connect en estas pruebas.
- La instalación 0.29 permanece en `ed12830`, con G2 bloqueada en el último FULL. No se publicó 0.29 ni se instaló Spaces. Quedan la aceptación física del binario, G2 con cuota autorizada, hosts gráficos y remotos compatibles, y aceptación conjunta de los proveedores y Spaces. Conservar las evidencias históricas y evitar repetir builds válidos.

## 16 de diciembre — binario 0.29.0 desde 9785109, OMEGA III y OMEGA IV

- Worktree principal `C:/Users/luigi/Desktop/axx2-graphics-evolution`, rama `codex/axx-luna-convergence`. Build desde `978510998ed4ee9ecfd73e0364f05b92d8347ebe` en `build/release-current/`: instalador `Axx_0.29.0_x64-setup.exe` SHA-256 `91157845F2E14E4BD1EF74A79B900451A6D26815B284A43197E58353430F20E5`; `Axx.exe` instalado en `%LOCALAPPDATA%\Programs\Axx\Axx.exe` SHA-256 `277C4CD3A8FFA61C40380524E8EA4A6CE48A3D2229100D030E91B5CC7CF1B60C`.
- Instalación verificada: `build/release-current/installed-runtime.json` (`INSTALLED_RUNTIME_STARTED`, versión 0.29.0, backend autenticado, 401 sin token, ventana nativa visible). `build/release-current/installed-files.json` PASS.
- OMEGA III FULL `build/omega3/runs/omega3-full-20261216-154735-b12729` sobre el binario instalado nuevo: `21/22 PASS`, `0 FAIL`, `1 BLOCKED` (G2 ChatGPT AX Connect por cuota, `BLOCKED_PROVIDER_QUOTA`, reserva 30 % preservada sin inferencia). `verify_omega_v3.py` confirma el resumen; 79 checksums sin discrepancias; 27,563 tokens; 7 operaciones zero-LLM.
- Probe de Spaces sobre el binario instalado en perfil temporal aislado: `build/omega4/runs/omega4-installed-277c4cd3-isolated/spaces-probe.json` PASS. Comprueba 12 Spaces personales con 12 Act owners distintos, tipo LIGHT disponible, crear/listar/detalle, Team Space ATLAS+SENTINEL, intake/prepare/handoff verificado SHA-256 con exclusión de `.env`, y ciclo `SUSPENDED -> READY -> ARCHIVED`.
- OMEGA IV `build/omega4/runs/omega4-installed-277c4cd3-isolated/acceptance.json`: `PARTIAL`; fixture de navegador PASS, Cua NOT_RUN; UI drag, cursores nativos, hosts remotos y Companion físico siguen sin verificar. El runner `scripts/run-omega-v4.py` acepta `--installed-probe` y refleja el recibo instalado en la matriz de criterios.
- Pruebas dirigidas de Spaces: `28 passed` (servicio, recursos, contexto de misión, browser binding, browser tool, Cua driver contratos, desktop spaces).
- Publicación: `release.py publish` PASS desde `main`; `v0.29.0` publicado como prerelease en GitHub (target `93531aa`, instalador SHA-256 `91157845F2E14E4BD1EF74A79B900451A6D26815B284A43197E58353430F20E5` verificado por GitHub). `release.json` y README actualizados y enviados (`fe8d22b`). El commit de publicación reutiliza los bytes exactos de build verificados; no se alteró el instalador.
- OMEGA IV completo uild/omega4/runs/omega4-installed-277c4cd3-complete/acceptance.json: PARTIAL con probe instalado aislado PASS, fixture de navegador PASS, Cua 0.76.3 nativo PASS y evidencias cloud historicas FORGE/PRISM/SCOUT verificadas sin inferencia nueva; 15 PARTIAL, 18 NOT_VERIFIED, 1 BLOCKED. Recibos WSL/SSH de 1396dce rechazados por hashes de scripts de prueba obsoletos; requieren regeneracion.
- 16 dic (post-publicacion): manifiestos de bloques SHA-256, limites acotados 4096 entradas / 512 MiB por archivo / 512 MiB por proyecto, verificacion de espacio libre, copia reanudable por bloques y compatibilidad con manifiestos previos en ackend/workspaces/resource_manifest.py + spaces.py; 35 pruebas dirigidas PASS (7 nuevas de transferencia). Pendiente integrarlo en el proximo build/instalacion (0.30.0).

## 0.30.0 - Spaces transfer manifests (publicado)

- Build desde 6a4774 en uild/release-0.30.0/: instalador SHA-256 CEB4032DC4B6583C8CF281B71E296E3DB84308D5150FD1D6C1D8FFD6EE093A50; Axx.exe instalado SHA-256 62B51EFE758A9A001CDDC72C5277C9AF3DEE0FEF2F419B96B0AF0274E975A431; installed-runtime.json 0.30.0 verificado.
- Companion PASS en fuente 0.30.0: 15 contrato, 155 backend (1 omitida), 89 navegador, 8 selector.
- OMEGA III FULL sobre binario instalado 0.30.0 (uild/omega3/runs/omega3-full-20261216-164050-ed7c82): 21/22 PASS, 0 FAIL, 1 BLOCKED (G2 ChatGPT AX Connect por cuota; reserva 30 % preservada). erify_omega_v3.py confirma el resumen.
- Probe Spaces aislado sobre binario instalado 0.30.0 PASS (uild/omega4/runs/omega4-installed-62b51efe/spaces-probe.json); OMEGA IV completo PARTIAL (uild/omega4/runs/omega4-installed-62b51efe-complete/acceptance.json): navegador PASS, Cua 0.76.3 nativo PASS, evidencias cloud historicas verificadas; 15 PARTIAL, 18 NOT_VERIFIED, 1 BLOCKED.
- v0.30.0 publicado como prerelease en GitHub (target 6a4774, asset sha256:ceb4032dc4b6583c8cf281b71e296e3db84308d5150fd1d6c1d8ffd6ee093a50 verificado); 
elease.json y README apuntan a 0.30.0 (4951b4e).

## 0.31.0 - GATE 0/1 checkpoint (sin build ni publicacion)

- Rama `codex/axx-luna-convergence` sobre `9375d65`. No se genero build ni release 0.31.0.
- GATE 0: `backend/workspaces/coordination.py`, `scripts/coordination.py`, `scripts/coordination.ps1`. Locks OS por recurso (`delivery`, `release`, `installed-app`, `runtime`), metadatos owner/run_id/PID/identidad/revision/heartbeat/recursos, TTL solo diagnostico: nunca se roba un lock cuyo proceso propietario sigue vivo; no se matan procesos ajenos. Integrado en release publish, build/install scripts, OMEGA III/IV runners y probe instalado. 5 tests PASS.
- GATE 1: `resource_manifest.py` valida manifiestos, usa hashing incremental sin read_bytes, temporales propios `.axxpart`, truncado al ultimo bloque valido, publicacion atomica de archivos, proteccion symlink/junction y contencion `destination_root`; devuelve bytes reutilizados y copiados. `spaces.py` anade transferencias persistentes (`space_transfers_v1`) con estado, progreso, cancelacion, reanudacion tras reinicio y API HTTP; `prepare_resource`/`handoff` usan el motor; portal Notch muestra progreso, cancela y reanuda (fixture navegador PASS). 55 tests dirigidos PASS.
- Companion PASS sobre fuente integrada: contrato 15, backend 155 (1 omitida), navegador 89, selector 8; recibo `build/companion-validation.json` SHA-256 `F3ED599A35EDCD8ABCB273AA80B0540070066F1332149AACD7F95244092BE5F1`.
- Pendiente de GATE 1: transferencia Desktop/Remote grande por bloques verificados (sigue ruta 4 MiB) y aceptacion nativa/instalada del nuevo visor de progreso.
- Evidencia resumida en `docs/hyperdrive/V0.31.0-LIVE-CONVERGENCE.md`. GATES 2-15 pendientes.

## 0.31.0 - GATE 3-12 checkpoint

- Commits `946e99f` y siguientes en `codex/axx-luna-convergence`. Sin build/instalacion/publicacion v0.31.0.
- GATE 3: HYPERDRIVE G2/G3/G4/G5/G8 (20 PASS), Sentinel (22 PASS), Cua/Guardian/leases reutilizados sin motores alternativos.
- GATE 4: `desktop_mission.py` replanifica tras rechazo sin efecto o entrada sin cambio observable; test dirigido PASS.
- GATE 5: `backend/workspaces/live_viewer.py` + rutas HTTP viewer (frame_id, timestamp, backpressure latest-wins, resolucion adaptativa, takeover, transformacion de coordenadas, disconnect/reconnect); 3 tests PASS. UI/nativo pendiente.
- GATE 7: ATLAS permite multiples tareas distintas por Act; dedupe por firma preserva tareas distintas; cierre runtime idempotente y cierre de space_browser tolerante a DB cerrada.
- GATE 8: 59 tests Magic Pen PASS. GATE 9: Code Studio/Nexus PASS tras correcciones (78 background + 13 document admission + 8 reminder UI).
- GATE 11: `scripts/run_model_arena.py`; 5 modelos Ollama Cloud x 10 casos reales; todos 10/10; sin ganador concluyente; latencia/tokens en `build/model-arena/arena-20261216-valid.json`; router sin cambio forzado.
- GATE 12: `scripts/run_dive_ab.py`; fast path 5 casos medido; captura Win32 GDI/DIB p95 19.482 ms vs legacy UIA 1065.415 ms (49.74x); baseline LLM NO DISPONIBLE declarado; `build/model-arena/dive-ab-20261216.json`.
- GATE 13 OMEGA V NOT_VERIFIED; GATE 14 PARTIAL; GATE 15 BLOQUEADO por criterios no cumplidos. Detalle en `docs/hyperdrive/V0.31.0-LIVE-CONVERGENCE.md`.
