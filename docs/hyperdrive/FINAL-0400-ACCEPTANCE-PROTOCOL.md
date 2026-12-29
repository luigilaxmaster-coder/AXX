# Protocolo de Aceptación Final — AXX 0.40.0 + PROJECT DIVE

> [!IMPORTANT]
> Distingue **validación automatizada** (`UNIT_SOURCE`, `LOCAL_REAL_EFFECT`, `REAL_PROVIDER`, `BROWSER_FIXTURE`, `SECURITY_INVARIANTS`) de **aceptación física humana** (`PHYSICAL_HUMAN`). Ningún script sustituye hablar con tu micrófono real y observar Axx en tu escritorio.

---

## 1. Gate automatizado previo (ejecutar cuando Claude termine 0.40.0)

```powershell
# Desde el worktree integrado o raíz limpia con 0.40.0
python scripts/run_final_0400_acceptance.py
```

Para re-ejecutar también el fixture visual de navegador y una prueba viva mínima en Ollama Cloud (`<$0.005`):

```powershell
python scripts/run_final_0400_acceptance.py --with-browser --live-cloud
```

Comprueba que `build/dive-support/final-0400-acceptance.json` tenga:
- `automated_all_pass: true`
- `SECURITY_INVARIANTS.windows_defender_realtime: true`
- `SECURITY_INVARIANTS.protected_files_touched: []`
- `SECURITY_INVARIANTS.auto_grant: false`, `auto_purchase_credits: false`, `ax_connect_reserve_pct: 30`

---

## 2. Requisitos previos del propietario (antes de la prueba física)

1. **Reautenticar `axxx3` (HTTP 401)** en `Ajustes → Proveedores` (Vault DPAPI) o confirmar desactivarlo mientras `axx1.1` (`$18.45`) actúa como conexión activa.
2. **Aceptar `AXX LIVE — PERSONAL` (P6/I2)** en `Ajustes → Autorizaciones` (revisar exclusiones de gestores de contraseñas).
3. *(Opcional)* **Google OAuth PKCE** desde `Centro Universal de Conexiones → Acceso rápido`.
4. *(Opcional, 208 MB)* Descargar **Canary (`canary-180m-flash`)** en `Ajustes → Voz` si deseas comparar frente a `faster-whisper-base` + lexicón dominicano.
5. **One-Touch DIVE:** abrir AXX → **«Configurar AXX DIVE»** → pulsar **«Auto-configurar, probar y guardar»**.

---

## 3. Checklist físico de 14 escenarios (`PHYSICAL_HUMAN`)

Marcar cada fila con fecha, micrófono/auricular usado, latencia percibida y evidencia (captura o nota):

| ID | Escenario | Criterio de éxito real | Estado |
|---|---|---|---|
| **P01** | Conversación por voz en español dominicano | Di *"Klk Axx, ¿cómo estás hoy?"*: responde en español natural con `gemma4:31b` y voz Piper `es_MX-ald-medium` (<1.2 s percibidos en puente/inicio). | PENDIENTE |
| **P02** | Abrir Spotify | Di *"Oye Axx, ábreme Spotify"*: ASR reconoce `Axx` + `Spotify`, Spotify se abre y Axx confirma la ventana real. | PENDIENTE |
| **P03** | Abrir Antigravity | Di *"Abre Antigravity"*: se abre `Antigravity` (`agy 1.5.20`) y reconoce el proyecto activo sin conflicto de archivos. | PENDIENTE |
| **P04** | Abrir Chrome y navegar | Di *"Abre Chrome y busca el clima"*: Chrome abre, captura corresponde a Chrome (no a Axx/otra ventana). | PENDIENTE |
| **P05** | Cambiar pestañas | Di *"Abre la otra pestaña"*: ejecuta `Ctrl+Tab` y cambia realmente de pestaña. | PENDIENTE |
| **P06** | Escribir en una aplicación | Dicta una frase corta dentro del Bloc de notas / editor activo: texto fiel y sin duplicados. | PENDIENTE |
| **P07** | Señalar un control | Pide señalar un botón visible: `gemma4:31b` apunta al control correcto dentro del HWND/monitor actual (sin desfase DPI). | PENDIENTE |
| **P08** | Varias instrucciones encadenadas | Pide 2–3 pasos seguidos: se ejecutan en orden y Axx informa el estado real de cada uno. | PENDIENTE |
| **P09** | Interrumpir y corregir (barge-in) | Mientras Axx habla, di *"Para un segundo"* o corrige la orden: corta el audio y responde a la nueva orden sin perder el turno. | PENDIENTE |
| **P10** | Control manual (takeover) | Mueve el ratón físicamente mientras DIVE ejecuta una acción: `PhysicalTakeoverGuard` pausa sin clics fantasma ni efectos duplicados. | PENDIENTE |
| **P11** | Conversar mientras un Act trabaja | Delega una tarea a un Act en segundo plano y hazle una pregunta normal a Axx en paralelo: ambos avanzan sin bloquearse. | PENDIENTE |
| **P12** | Recuperación ante fallo/401 | Fuerza o verifica un proveedor con HTTP 401 (`axxx3`): el error permanece visible (no oculto) y el router usa respaldo verificado (`axx1.1` / `deepseek-v4.1-flash:1214`). | PENDIENTE |
| **P13** | Utilizar herramienta MCP | Ejecuta una herramienta MCP autorizada (ej. consulta en vault Obsidian autorizado o GitHub): resultado real y trazable; `.obsidian` bloqueado. | PENDIENTE |
| **P14** | Persistencia tras reinicio | Cierra completamente Axx, reábrelo y confirma perfil `recommended`, `gemma4:31b`, Piper `es_MX-ald-medium`, 12 voces de Acts y `hybrid_duplex`. | PENDIENTE |

---

## 4. Pruebas de audio físico / AEC y Android Companion

- **Altavoces + double-talk:** hablar con altavoces activos (sin auriculares) y verificar que Axx **no se auto-interrumpa** con su propia voz. Si ocurre eco fuerte, documentar umbral y usar auriculares o AEC3 físico.
- **Audio dominicano real:** leer las 12 frases de `scripts/bench_dominican_asr.py` (`D01`–`D12`) con voz real y registrar si hay errores nuevos para ampliar `backend/speech/dominican_asr_lexicon.py`.
- **Android Companion (solo cuando proceda):** ejecutar `python scripts/validate_companion.py --output build/companion-validation.json`, confirmar firma/versionCode del APK e instalación física por separado de la versión desktop.
- **Revisión de procesos residuales:** tras dejar Axx en reposo >3 min, verificar que el proceso hijo `piper_worker.py` se auto-cierre (`idle_timeout_seconds=180`).
