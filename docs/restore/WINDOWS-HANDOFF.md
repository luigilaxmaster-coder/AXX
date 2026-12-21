# Handoff Windows — PROJECT RESTORE (para OpenCode o Codex en el PC del propietario)

Responsable principal: la sesión de Claude que publica en la rama `claude/axx-project-restore-u6yrr5`.
El agente local ejecuta y valida; no decide alcance ni autoriza nada en nombre del propietario.

## Reglas

- No instales una build, no cambies la versión, no publiques releases, no hagas force push.
- No cambies la configuración de Codex, Ollama, Vault, SENTINEL, Guardian ni Defender.
- No copies credenciales, conversaciones, correos de cuenta, muestras de voz ni pesos a la evidencia.
- No modifiques los worktrees existentes (`axx2`, `axx2-*`, `axx-audit-sentinel`); trabaja en uno nuevo.
- Usa la identidad Git del propietario y ningún trailer `Co-authored-by`.

## G1 · AX Connect (siguiente paso)

1. Crea un worktree limpio de la rama de trabajo:

   ```
   git -C C:\Users\luigi\Desktop\axx2 fetch origin claude/axx-project-restore-u6yrr5
   git -C C:\Users\luigi\Desktop\axx2 worktree add C:\Users\luigi\Desktop\axx-restore origin/claude/axx-project-restore-u6yrr5
   cd C:\Users\luigi\Desktop\axx-restore
   ```

2. Con el Python del entorno de desarrollo (3.12, dependencias de `requirements-windows-cp312.lock.txt`):

   ```
   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\restore\run-g1-windows.ps1 -Python <ruta a python.exe>
   ```

   Es de solo lectura: no envía turnos, no usa cuota y no toca la app instalada.

3. Devuelve la evidencia:
   - Copia `build\restore\g1\g1-summary.json`, `transport-default-discovery.json` y los
     `contract-*.json` a `evidence\restore\g1\windows\`.
   - Revisa que no contengan correo, tokens ni rutas con datos privados (solo nombres de archivo y hashes).
   - Commit y push a una rama propia (`codex/restore-g1-windows-evidence`) y comenta el enlace en el PR
     de `claude/axx-project-restore-u6yrr5`. No empujes a la rama de Claude sin coordinar.

## Qué decide cada resultado

| Resultado | Lectura |
| --- | --- |
| `codex_candidates` vacío o `transport.error = RUNTIME_MISSING` | Codex no está donde Axx lo busca (`%APPDATA%\npm`). RC-001/RC-002. |
| `transport.error = VERSION_MISMATCH` | Versión instalada fuera de 0.160.0 / 0.178.0. RC-002. |
| `transport.result = PASS`, `authenticated = false` | Transporte sano; falta iniciar sesión en Codex con ChatGPT. |
| `authenticated = true`, `catalog_size = 0` | Catálogo vacío con sesión: causa nueva, adjuntar `transport-default-discovery.json`. |
| `connect_tests` con fallos distintos de los 6 de entorno | Regresión: adjuntar `connect-tests.log`. |

## Pruebas que solo puede hacer el propietario

- Iniciar sesión en Codex con su cuenta de ChatGPT.
- Pulsar «Probar respuesta y usar modelo» en la app (usa cuota del plan; respeta la reserva del 30 %).
- Autorizar la instalación de una build nueva (G10).
