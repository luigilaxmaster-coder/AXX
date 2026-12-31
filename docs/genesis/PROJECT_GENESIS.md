# PROJECT GENESIS: estado a 21 de diciembre de 2026

El tráiler **no existe todavía**. La preproducción está a medias, detenida por el tope diario de la conexión de Ollama Cloud.

| Puerta | Estado | Prueba |
|---|---|---|
| Los 12 Acts trabajan con herramientas reales | PASS (código fuente, modelos reales) | `ACT_CAPABILITY_MATRIX.json`: 12 tareas, 12 con archivos y SHA-256 |
| Equipo específico para el vídeo | PASS | Equipo "GENESIS · Equipo de cine de AXX" creado en la aplicación instalada |
| Investigación de 120 vídeos | BLOCKED | La búsqueda web de los Acts necesita la versión nueva instalada. 0 vídeos analizados |
| Inventario del producto | PARTIAL | Los Acts grabaron 8 apartados; `inventario.json` no se terminó |
| Tres narrativas | PASS | `narrativas.md`, escrita por MUSE sin intervención |
| Selección, guion, ritmo, storyboard, estilo, música | PENDING | LEDGER empezó la selección cuando se agotó el tope |
| Montaje y revisiones completas (mínimo 3) | PENDING | Ninguna versión montada |
| Piezas derivadas, subtítulos, making-of | PENDING | Encargo preparado en `briefs/3-versiones.md` |

## Qué hicieron los Acts y qué hizo la asistencia técnica

Los Acts, solos: planificación de cada misión, lectura de hechos, formas 3D, capturas, revisión de formas y narrativas.

Intervenciones externas (asistente de programación, no Acts):
1. Construyó las herramientas (archivos, código, web, render, captura, medida, mirada, formas).
2. Corrigió el lector de llamadas cuando los modelos usaban variantes del formato.
3. Hizo que las misiones esperen a la nube y al tope diario en vez de fallar.
4. Escribió los encargos (`briefs/`) y los hechos de partida (`entrada/`).
5. Detuvo y relanzó la misión varias veces tras cada arreglo.
6. Conectó el motor del código fuente con los modelos a través de la aplicación instalada, que conserva las credenciales.

## Para continuar

1. Que se renueve el tope diario (medianoche UTC) o que el propietario lo suba.
2. Instalar la versión nueva: habilita la búsqueda web de los Acts.
3. Decidir cómo analizar vídeos de YouTube: clave gratuita de YouTube Data API o permiso para usar Gemini con enlaces de YouTube.
