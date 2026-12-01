# 08 | Fuentes, decisiones y licencias

## Referencias primarias
AXX snapshot del árbol: https://github.com/luigilaxmaster-coder/AXX/tree/10292f1583be1e4a7e8f56390fd5132077508ab8
- https://github.com/luigilaxmaster-coder/AXX/blob/main/docs/UNIFIED-EXECUTION.md
- https://github.com/luigilaxmaster-coder/AXX/blob/main/docs/COMPUTER-USE.md
- https://github.com/luigilaxmaster-coder/AXX/blob/main/docs/anticipation/ARCHITECTURE.md
- https://github.com/luigilaxmaster-coder/AXX/blob/main/docs/anticipation/IMPLEMENTATION-STATUS.md
- https://github.com/luigilaxmaster-coder/AXX/blob/main/docs/anticipation/GOAL-PROGRESS.md
- https://github.com/luigilaxmaster-coder/AXX/blob/main/docs/anticipation/SCOPED-MEMORY.md
- https://github.com/luigilaxmaster-coder/AXX/blob/main/docs/anticipation/MISSION-ATTENTION.md

CUA snapshot: https://github.com/trycua/cua/tree/6dd427892a9e716efb8efb7fe270ab9fed92f700
- https://github.com/trycua/cua/blob/main/libs/cua-driver/README.md
- https://github.com/trycua/cua/blob/main/libs/cua-driver/contract/manifest.json
- https://github.com/trycua/cua/blob/main/libs/cua-s1/MODEL_CARD.md
- https://github.com/trycua/cua/blob/main/legal/LICENSING.md
- https://github.com/trycua/cua/blob/main/LICENSE.md
- https://cua.ai/docs/cua-driver/concepts/platform-support
- https://cua.ai/docs/cua-driver/concepts/how-cua-driver-works
- https://cua.ai/docs/cua-driver/guides/permissions
- https://cua.ai/docs/cua-driver/reference/mcp-tools
- https://cua.ai/docs/cua-driver/reference/cli/serve-and-configure
- https://cua.ai/docs/cua-bench/quickstart
- https://cua.ai/docs/cua-bench/guides/write-a-task
- https://developers.openai.com/plugins/concepts/skills
- https://developers.openai.com/plugins/build/skills

Las rutas main y docs web son móviles: registrar versión exacta y fecha de consulta durante G0. No se realizó auditoría integral de dependencias transitivas. Esta especificación describe una arquitectura propuesta, no resultados de prueba de AXX. CUA publicita soporte multiplataforma con límites específicos; verificar por ruta/versión.

## Licencias
CUA Driver, SDK, código CUA-S1, Lume: MIT por documentación upstream salvo excepciones de directorio/dependencias. CUA Bench general no equivale a CUA Driver Bench (FSL en versiones recientes). Spaces, Spacesd, Keyvault, streaming cliente y otros componentes: FSL-1.1-MIT, con restricciones sobre servicios competidores y cambio a MIT tras dos años según release. CUA Perception incluye artefactos AGPL-3.0; no redistribuir ni ofrecer sin revisar obligaciones. `cuabot` tiene advertencia de seguridad, no usar. `cua-agent`, `cua-computer`, `cua-som` descontinuados. Pesos CUA-S1 y modelos base: licencia por artefacto y revisión, no asumir MIT por código. Mantener notices, copyright, SBOM y lockfiles. No copiar marcas/diseño visual; estudiar mecanismos y documentar atribución. Revisión jurídica antes de FSL/AGPL o distribución comercial.

## ADR propuestos
| ADR | Decisión | Alternativa rechazada / motivo |
|---|---|---|
| 001 | extender AXX sin nuevo ejecutor | fork completo CUA: duplicación y pérdida de identidad |
| 002 | MCP stdio supervisado primero | SDK nativo inmediato: mayor complejidad de ABI sin baseline |
| 003 | evento local + captura adaptativa | streaming permanente a modelo: coste, privacidad y latencia |
| 004 | SQLite y proyecciones existentes | base distribuida obligatoria: complejidad innecesaria |
| 005 | evidencia separada del reporte | confiar en mensaje de agente: éxito falso |
| 006 | worktrees y leases | varios escritores sobre misma rama: conflicto |
| 007 | evolución de skills evaluada, código vía revisión | modificación automática de producción: pérdida de control |
| 008 | flags off y grants independientes | habilitar todo por Full: expansión de permisos |
| 009 | Windows primero, sandbox opcional | Lume en Windows: no corresponde a plataforma |
| 010 | Markdown+schemas repo-ready | PDF como fuente primaria: difícil versionado e integración |

Reabrir ADR si una medición o limitación demuestra necesidad; registrar alternativa, evidencia, impacto, migración y revisión. No cambiar decisiones solo para que un gate pase.
