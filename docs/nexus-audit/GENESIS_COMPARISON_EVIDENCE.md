# Comparaciones recuperadas del inventario

10 de diciembre de 2026. La suite focal de siete pruebas pasó con estado local aislado. El registro `GPT62-COMPARISONS-RESUMED` enlaza su log y hash. Estas comparaciones cubren capacidades concretas y conservan sus límites.

| ID | Referencia oficial | Comportamiento demostrado en AXX | Límite |
|---|---|---|---|
| B-012 | [Mem MCP](https://docs.mem.ai/mcp/overview) | Recuperación híbrida de notas con grafo y revocación en Knowledge Fabric. | El ensayo usa corpus local y carece de cuenta Mem. |
| B-019 | [TypingMind Prompt Library](https://custom.typingmind.com/features/prompt-library) | Biblioteca de prompts guardados, variables y listado en AXX. | La distribución administrada entre equipos requiere evidencia adicional. |
| B-026 | [Continue autocomplete](https://docs.continue.dev/customize/model-roles/autocomplete) | Inserción de sugerencia local y comprobación del contexto de prefijo y sufijo. | El completado probado es determinista. La generalización de un modelo FIM necesita evaluación propia. |
| B-027 | [Pieces Long-Term Memory](https://docs.pieces.app/products/desktop/configuration/long-term-memory) | Origen autorizado de selección de navegador, aislamiento y eliminación por scope. | La captura de todas las aplicaciones tiene una aceptación distinta. |
| B-029 | [Cascade checkpoints](https://docs.devin.ai/desktop/cascade#named-checkpoints-and-reverts) | Previsualización selectiva de hunks, aceptación y rechazo con CAS. | El ensayo de un archivo no acredita toda una misión de edición multiarchivo. |
| B-031 | [Sider Full Page Chat](https://sider.ai/help-center/feature-guides/full-page-chat) | Contexto de página, procedencia y aislamiento en extensión y extracción HTML. | Falta respuesta final producida por modelo sobre ese contexto en el flujo comparativo. |

La evidencia de comparación no amplía el estado funcional de F, C, K, S, I o D. Los estados de esos requisitos mantienen sus propios criterios.

## Superficies de escritorio · 11 de diciembre de 2026

Autorización visual explícita del propietario. `48a5741` añade superficies por tokens existentes, títulos de 25 px ajustados por escala, controles con foco visible, filas agrupadas, estados semánticos y bordes de 26 px. Conserva tipografía, colores personalizados y selección de identidad. No cambia los diez baselines protegidos ni los bytes del renderer de avatar.

La evidencia [desktop-surfaces-review](evidence/genesis-desktop-surfaces-review.json) contiene 12 estados de captura, foco y movimiento reducido, 28 verificaciones de interacción, contraste sin infracciones en nueve vistas y ambos temas, y contratos de Magic Pen/Code Studio. El contraste ahora produce un código de fallo cuando encuentra infracciones. El fixture de Magic Pen deja salir al proceso si falta Chromium, sin retener el servidor HTTP.

La comparación válida usa fuentes comprometidas `c6eeaa4` y no el override histórico de `412ced1` del primer intento. Los resultados son Chromium con datos de prueba. No equivalen a instalación activa, aprobación visual del propietario, aceptación nativa, calidad profesional generalizada o validación física Android. OMNI permanece inactivo.
