# Project Genesis · Checkpoint

- Directiva íntegra [GENESIS_OBJECTIVE.md](./GENESIS_OBJECTIVE.md), SHA-256 `f889e94d49659ba57946a7c8f78eb37d9f6e4f39847901d0377e1aab1e1df361`. Se cotejó con `C:\Users\luigi\Downloads\SHA256.txt`.
- Paquete original `C:\Users\luigi\Desktop\1212`. Manifiesto de 16 entradas verificado, SHA-256 `9ae6b1c158400013717732da25549a3bc6c9a0f6bb1b174b715e53ac445a8bd5`.
- Rama `codex/axx-nexus-core-convergence` en `C:\Users\luigi\Desktop\axx2-nexus-convergence`. Base de este incremento `e7f8cb2`. El árbol original `C:\Users\luigi\Desktop\axx2` tenía 47 entradas en `git status --porcelain` al cotejar. El merge `97a70f3` sigue como ancestro.
- Código de admisión Acts `2fb5505abf122f8cc12206c41bda51a6e2bdbf3e`. Matriz con 54 `PARTIAL` y 202 `UNASSESSED`. Evidencias del 5 de diciembre de 2026 archivadas en `C:\Users\luigi\Desktop\axx2-nexus-evidence\2026-12-05-2fb5505` y enlazadas por hash en el ledger. Consumo externo registrado para este incremento USD 0.
- El detalle de código, pruebas, recibos, riesgos y recuperación queda en el [checkpoint de auditoría](../nexus-audit/checkpoint.md). Las decisiones se mantienen en los [ADR existentes](../nexus-audit/ADRs.md).
- Continuar según el [backlog](./GENESIS_BACKLOG.json), [handoff](../nexus-audit/handoff.json) y [ledger](../nexus-audit/test-ledger.json). El objetivo de G0 a G9 permanece activo. Las dependencias de aceptación externa se resuelven por requisito.

### Estado del incremento de cancelación

- Código `12094f74941c2a659b27172865cd62b35ea08951`. TaskGraph conserva intentos, señal y recibos al cancelar y conciliar una salida de proceso. [Checkpoint técnico y alcance](../nexus-audit/checkpoint.md).
- Inventario 67 `PARTIAL` y 189 `UNASSESSED`. Los resultados de este incremento se archivan en `C:\Users\luigi\Desktop\axx2-nexus-evidence\2026-12-05-12094f7`. Consumo externo USD 0.
- El próximo trabajo de G1 se encuentra en `G1-CAPABILITY-AUTHORITY`. Empezar por compartir el contrato tipado de un artefacto local y comprobar la revisión y el permiso del Act antes de su lease. El replay general y la aceptación G2–G9 permanecen en el objetivo maestro.

### Estado del incremento de autoridad por recurso

- Código `9dc0bdc727954a5d0e1a304b61de55b19a0cb158` para el contrato y `b702c4cd81fce476385ce198c22c94cc7232a9c2` para los flags al reclamar tareas. Se demostró la escritura local protegida y los rechazos antes del efecto con permisos ausentes, agotados, reemitidos o fuera de alcance.
- Matriz con 75 `PARTIAL` y 181 `UNASSESSED`. Evidencias de este incremento en `C:\Users\luigi\Desktop\axx2-nexus-evidence\2026-12-05-b702c4c`. Consumo externo USD 0.
- G1 continúa por replay de estado y recibos y por autoridad de los demás adaptadores. No dar por completa la aceptación de hardware, proveedor ni G2–G9. Ver [contrato](../nexus-audit/g01-execution-contracts.md) y [checkpoints técnicos](../nexus-audit/checkpoint.md).
