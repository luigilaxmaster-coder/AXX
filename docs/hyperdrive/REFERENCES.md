# Decisiones de integración

Revisión del 14 de diciembre de 2026. Las referencias orientan las pruebas. No se copiaron pesos ni implementaciones externas.

| Fuente | Decisión y evidencia necesaria |
| --- | --- |
| [Microsoft UFO](https://github.com/microsoft/UFO) | Su combinación de acciones por API e interfaz y su coordinación mediante grafos encajan con CommandService y TaskGraph. Conservar autoridades de Axx y permitir un solo propietario de la entrada física. |
| [OmniParser](https://github.com/microsoft/OmniParser) | El análisis de iconos por imagen resulta pertinente cuando falta UIA. Evaluar por separado con regiones autorizadas, coste de memoria y precisión en controles sin etiqueta antes de adoptar pesos. |
| [UI-TARS Desktop](https://github.com/bytedance/UI-TARS-desktop) | Mantener separados decisión, ejecución y recibos de herramientas. Medir tiempo y efectos del paso en el ejecutor local, sin adoptar otra pila de escritorio. |
| [GUI-Actor](https://github.com/microsoft/GUI-Actor) | Sus regiones candidatas motivan comprobar el destino con una segunda observación. Una región candidata no concede permiso ni prueba un efecto. No se midió su modelo en este equipo. |
| [Playwright](https://github.com/microsoft/playwright) y [comprobaciones de interacción](https://playwright.dev/docs/actionability) | Conservar Playwright para comprobar la interfaz real en Chromium y exigir unicidad, estado habilitado y vigencia antes de señalar o actuar. Separar la prueba de WebView2. |
| [Windows Agent Arena](https://github.com/microsoft/WindowsAgentArena) | Separar aplicación de prueba y comprobador del resultado. Las pruebas Win32 de Axx no equivalen a ejecutar el conjunto de WAA. |

No se compararon resultados con Skydive. Para una comparación válida faltan la misma batería, hardware, presupuestos, versión del producto y criterios de éxito.
