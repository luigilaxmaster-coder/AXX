---
name: axx-graphics-standard
description: Estándar permanente para diseñar, implementar, revisar y probar cualquier interfaz, material, animación, ventana o componente de AXX. Aplicar a todo cambio visual sin importar el modelo.
---
# Procedimiento obligatorio
1. Leer AGENTS.md y las reglas específicas del módulo. Leer `docs/design-system/GRAPHICS-STANDARD.md` y `docs/design-system/acceptance.json` desde la raíz del repo.
2. Identificar HEAD, rama, runtime cargado, cambios ajenos y superficie afectada. Capturar antes de modificar. Reproducir defectos.
3. Reutilizar los tokens, componentes y controladores existentes; consolidar autoridades duplicadas. No añadir una skin global indiscriminada.
4. Aplicar material, layout y comportamiento del estándar. Consultar las referencias originales cuando se tome una decisión artística nueva.
5. Actualizar la GUI de referencia con el componente real y sus estados; no crear una copia simulada. Mantener paridad con el producto.
6. Ejecutar pruebas pertinentes de interacción, visuales, accesibilidad y rendimiento. Para ventanas, DPI, transparencia y click-through, exigir Windows/WebView2 real.
7. Registrar resultados, capturas, versión, entorno, comandos y limitaciones. Corregir regresiones antes de promover. No declarar PASS sin evidencia.
