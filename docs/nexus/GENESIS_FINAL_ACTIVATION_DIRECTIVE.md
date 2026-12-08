# GENESIS — FINAL ACTIVATION & PRODUCT DELIVERY

> Directiva operativa de cierre añadida sobre el Goal maestro vigente [GENESIS_OBJECTIVE.md](./GENESIS_OBJECTIVE.md) (`SHA-256 F889E94D49659BA57946A7C8F78EB37D9F6E4F39847901D0377E1AAB1E1DF361`), [GENESIS_OBJECTIVE_AMENDMENT_01.md](./GENESIS_OBJECTIVE_AMENDMENT_01.md), `ADR-019` y `ADR-020`.
> Punto de partida registrado: commit `e9bc171e6af8ecdc8e7ce1e28dabc6dfd9f6c8e2` (`122 VERIFIED_INTEGRATION`, `131 PARTIAL`, `3 UNSUPPORTED`, `0 MISSING`, `0 UNASSESSED`).

## 1. Cierre de pendientes internos
- Resolver el requisito `PACKAGING_OR_BUILD_REQUIRED` (`S-022`).
- Completar las partes automatizables de los dos requisitos `CONFIGURATION_REQUIRED` de `n8n` (`C-046`) y `Home Assistant` (`C-047`).
- Investigar individualmente los `36` requisitos `PHYSICAL_DEVICE_REQUIRED` y comprobar que ninguno permanece bloqueado incorrectamente por hardware (separando ensayos automatizables con audio/imágenes/vídeos/simulaciones/fixtures UIA de los que requieren inevitablemente hardware físico).
- Conservar la exclusión autorizada de ensayos `2h/8h` y validación en múltiples PC sin introducir nuevos bloqueadores equivalentes.

## 2. Centro de activación de capacidades
- Consolidar configuración, proveedores e integraciones en una experiencia coherente sin exigir configurar todas las aplicaciones, cuentas o modelos.
- Mostrar estado real en taxonomía de 9 estados (`Disponible`, `Configuración necesaria`, `Conectar cuenta`, `Descargar modelo`, `Aplicación local requerida`, `Permiso necesario`, `Dispositivo requerido`, `No compatible`, `Error recuperable`).
- Activación progresiva y degradación funcional controlada.

## 3. Consolidación de los 79 requisitos externos
- Agrupar por proveedor, cuenta, autorización y operación; calcular conexiones mínimas necesarias; una autorización habilita todos sus requisitos dentro de los scopes concedidos.
- Flujos oficiales de conexión, diagnóstico, renovación, revocación y verificación sin inventar credenciales.

## 4. Modelos y aplicaciones locales
- Gestor de instalación/configuración de modelos compatibles con fuente, licencia, tamaño, requisitos, disponibilidad, integridad (SHA-256) y compatibilidad, con selección individual bajo demanda.
- Descubrimiento de aplicaciones locales y guías de activación de extensiones (`axx-browser-companion`, `axx-vscode`) sin instalar software de terceros sin autorización.

## 5. Magic Pen y Creative Studio
- Validar precisión numérica y convergencia de FEM/CFD frente a soluciones analíticas de referencia, manteniendo diferenciación entre simulación científica, cinemática y aproximación educativa.
- Evaluar calidad visual generalizada frente a PC V10; mantener `MAGIC PEN — OMNI PROFESSIONAL` inactivo hasta aprobación visual explícita del propietario.
- Distinguir claramente generación procedural, edición multimedia y generación mediante modelos de IA en Creative Studio.

## 6. Experiencia final de usuario
- Conservar identidad original, avatar, Obsidian, Optical Glass, formas, radial, Notch y `mobile/design-baseline.json`.
- Exponer capacidades nuevas desde interfaces normales de AXX sin depender de llamadas HTTP manuales ni exponer 256 IDs técnicos en la UI.

## 7. Verificación final y 8. Entrega
- Ejecutar pruebas técnicas profundas (`RAG`, `FEM/CFD`, `Creative Studio`, `Chrome Extension`, `VS Code`, `Magic Pen V10`, diseño, APK currency), reconstruir artefactos Windows afectados, validar companion/UIA, y entregar guía de activación agrupada por aplicaciones y recursos conservando intactos instalación productiva, credenciales y baselines protegidos.
