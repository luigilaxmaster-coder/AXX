# PROJECT INFINITY — estado canónico SKYLINE

Este es el único estado operativo actual. La directiva vigente es [PROJECT SKYLINE](PROJECT-SKYLINE.md); conserva OMEGA, APEX y VERTEX sin promover sus pruebas a aceptación nueva.

- Rama: `codex/axx-skyline-final`.
- Worktree activo: `C:/Users/luigi/Desktop/axx2/.claude/worktrees/axx-product-refinement-277992` (rama `claude/axx-vertex`, avanzada por fast-forward sobre `78b8da20`; el lote se publica también en `codex/axx-skyline-final`). El worktree Codex `C:/Users/luigi/.codex/worktrees/axx-skyline-final/axx2` se conserva intacto; su trabajo sin commit se recuperó byte a byte en este lote.
- Base reconciliada: `8eec0b67`. `6deb7151` ya contiene `d3a2e60a`, `2e10ed69` y el lote APEX de Codex mediante `5a866568`. La convergencia registra además el snapshot Codex `b140d86d` sin duplicar su contenido.
- Los cuatro archivos locales de Claude se conservaron byte a byte en `0de0bfcf`; el worktree Claude original permanece intacto. Hashes de recuperación: `build/skyline/claude-local-snapshot.json`.
- Versión de fuente 0.37.1; ninguna nueva instalación, publicación, APK ni modificación de main. Consultar `git log -5 --oneline` y `git status --short` para el incremento activo.
- Defender: lectura real en esta recuperación `AMServiceEnabled=True`, `AntivirusEnabled=True`, `RealTimeProtectionEnabled=True`. Bearfoos/Microsoft sigue sin resolución documentada; no ejecutar candidatos cuestionados ni restaurar cuarentena.

## Incremento activo y evidencia

- Npm regenerado mediante `npm ci --ignore-scripts --no-audit --no-fund`, nueve paquetes. Monaco 0.57.0 generado desde fuente con DOMPurify 3.5.0; no se copió un bundle antiguo ni se construyó una candidata nativa.
- Tres fallos de Monaco/LSP/Code Studio/guía: regresión focalizada **3 PASS**, `build/skyline/monaco-regressions.log`.
- Cinco fallos adicionales de G1: **5 PASS y 12 subtests**, `build/skyline/g1-failures-focused.log`. Se corrigió un defecto real: el catálogo acotado de planificación descartaba la capacidad recién activada para el mismo objetivo. Ahora prioriza solamente esa revisión/digest activos; no concede permisos ni cambia aprobaciones. Fixtures actualizados a los contratos reales: raíces confiables, doce generadores y veintiséis herramientas OMNIS; validación VIE por capacidades declarativas.
- Grabación: propietario nativo de controles preservado; MIME real en el harness y pausa/reanudación desde avatar para una grabación ya autorizada, con deduplicación. **PASS BROWSER_FIXTURE**, `build/skyline/native-capture-fixture.log`. Música: **PASS BROWSER_FIXTURE**, `native-music-fixture.log`. No son aceptación nativa de AXX.
- Spaces 2.0 evoluciona sobre `6deb7151`: respuestas cercadas por selección y apertura; caché de previews descartada al cerrar; ninguna recuperación tardía reinicia el polling. Spaces es el acceso 48 del catálogo existente, no un router nuevo. En Design Lab el DOM original es inerte: sin peticiones, sin polling y sin acciones de pestaña, misión, permisos ni servicios externos. Las preferencias de ventana y componente se conservan al reabrir y en un renderer nuevo; el avatar queda intacto. Harness final **PASS** a 320, 390 y 1366 px, claro y oscuro, en `build/skyline/spaces-studio/receipt.json`. Launchers del catálogo: **48 PASS**.
- Rendimiento (BROWSER_FIXTURE, Chromium headless con GL por software, 1366×768): hilo principal en reposo 23,52 → 11,59 %; tras recorrer 42 superficies, 21,35 → 11,91 %; ~60 FPS. Datos en `build/skyline/renderer-{baseline,candidate,final}.json`. Delta posterior: Música no reescribe su vista oculta en cada tick si no suena; los eventos de Música siguen sincronizando. Ese delta solo elimina trabajo y no se volvió a medir. CPU total, GPU física y DPI real no se infieren de estos datos.
- Defecto real corregido: si `/chat/conversations` devolvía `null` (backend todavía no listo), `chatWorkspace.chats` lanzaba una excepción y abortaba la inicialización del Notch (`Axx.notch` quedaba sin definir). Ahora la respuesta se valida en el límite y se conserva el último listado válido. Chat workspace, grupos y navegación del Notch: **PASS**.
- Spaces Live/Focus: cursores de los Acts desde `/cursors/frames`, limitados a `space:<id>` y a fotogramas con evento de herramienta correlado (I-10); sin evento no se muestran. Vista previa real del escritorio vinculado (`desktop-preview`, PNG); un escritorio sin vincular no dibuja una pantalla falsa. Conversación con el equipo en curso mediante `run-correct` protegido, con confirmación `corrected`. Harness: **PASS** en 320/390/1366 px, claro y oscuro.
- Acts: «Pon a FORGE a trabajar en el código, a PRISM en el diseño y a SENTINEL a verificarlo, mientras seguimos hablando» mezclaba la cláusula de PRISM con la de FORGE. Ahora una cláusula sin verbo reutiliza el anterior: FORGE y PRISM producen en paralelo y SENTINEL verifica a ambos mediante el equipo TaskGraph existente. Prueba de regresión con la frase literal; 7 pruebas de delegación y 34 relacionadas **PASS**.
- Ajustes: el atajo de invocación sale del acelerador que registra el host nativo (`Alt+Shift+A` → «Alt + Mayús + A»). Ajustes, Ayuda, el aviso al ocultar y el botón de restaurar ya no se contradicen; antes la Ayuda y el aviso decían «Ctrl + Alt + Espacio». La fila «Iniciar con Windows» se oculta, porque el host no implementa `set_autostart` y estaba siempre deshabilitada. Harness phase7: los 5 fallos previos eran rutas obsoletas (controles detrás de «Avanzado» y `cu-start`, eliminado en 17795957); ahora **34 PASS**. Captura: `build/skyline/settings-after-1440x900.png`.
- SKYLINE/Live (FF23): las ventanas de gestores de contraseñas y autenticadores ya no pueden ser objetivo de captura ni de acciones; antes solo lo eran KeePass y 1Password. Regresión Live sin cambios: backend **264 PASS**, UI freefall/lifecycle/manual-control/one-touch **PASS** (BROWSER_FIXTURE).

## Próxima acción exacta

1. Companion: **PASS, 268 pruebas + 1 SKIP** (16 + 155 + 90 + 8) sobre los inputs de `178de2de`; recibo en `build/companion-validation.json` (copia en `build/skyline/companion-178de2de.json`). Validación física: recibo aparte, no ejecutada. Regenerar solo si cambia un input del contrato. `Axx.html` cambió después (`Ajustes`): regenerar antes de cualquier publicación.
2. Spaces: superponer cursores sobre el fotograma solo cuando el backend publique el espacio de coordenadas de la superficie; hasta entonces se listan sin dibujarlos. Integrar el visor/takeover del escritorio dentro del studio reutilizando `viewer-*`. Preservar el guard foreground de LiveGuide.
3. Reconciliar los dos fallos Win32 restantes con evidencia aislada; no marcar resuelto el timeout GDI ni la aceptación física sin ejecutarlos legítimamente.
4. CSP sobre Monaco regenerado; un único Companion sobre los inputs finales estables. Actualizar evidencia/matrices sin cambiar estados históricos por inferencia.
5. Commit/push por lotes a la rama SKYLINE; no force ni main. La recuperación ya está comprometida localmente; confirmar remoto al publicar cada lote de fuente.

## Límites vigentes

- Sin inferencias facturables nuevas, compras, modelos pesados ni cambios de perfil real/Vault. Ollama Cloud principal, DeepSeek Flash rápido, MiMo Pro complejo, Gemini Live 1 minimal y REFLEX determinista conservados. Laya opcional, AX Connect reserva 30 % y compras automáticas desactivadas.
- BYOK sin tope local conserva autorización por identidad de conexión/credencial; no elimina cuotas externas, ledger, concurrencia ni cancelación.
- La reorganización de las demás superficies, integración audiovisual y escenario integral SKYLINE no se declaran completos por recuperar código o pasar fixtures. Instalación, WebView2/DPI, voz humana/AEC, Companion físico y FF30 siguen siendo gates distintos.
- R01–R89 y FF01–FF30 conservan sus clasificaciones. El agregado OMEGA V no debe convertirse en PASS completo mientras falte aceptación obligatoria.

## Historial y referencias

El estado anterior íntegro se conserva en [historial al recuperar SKYLINE](PROJECT_INFINITY_HISTORY-SKYLINE-20261220.md), además del [historial OMEGA](PROJECT_INFINITY_HISTORY-20261218.md). Sus estados operativos son históricos; no sustituyen este checkpoint.

[VERTEX](PROJECT-VERTEX.md) · [APEX](PROJECT-APEX.md) · [APEX II](PROJECT-APEX-PHASE-II.md) · [PRESENCE](PROJECT_PRESENCE.md) · [FF01–FF30](FREEFALL-PARITY.md) · [R01–R89](PRESENCE-ACCEPTANCE.csv) · [aceptación](FINAL-ACCEPTANCE-PROCEDURE.md) · [SENTINEL](../security/SENTINEL-CODEX-HANDOFF.md) · [expediente Defender](../security/DEFENDER-20261218-MICROSOFT-SUBMISSION.md).
