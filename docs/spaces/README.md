# AXX Spaces — estado de desarrollo

## Alcance disponible

- Doce espacios lógicos persistentes, creación idempotente, estados y equipos con miembros definidos.
- El portal del Notch permite seleccionar un espacio, preparar recursos, iniciar una misión y solicitar pausa, reanudación o cancelación.
- Los archivos y proyectos se copian a un directorio propio con verificación SHA-256. Los proyectos tienen límites de 512 entradas y 64 MiB. Se excluyen entradas ocultas, dependencias, directorios de credenciales y extensiones de claves conocidas. El recibo indica cuántas entradas se excluyeron. Revise el contenido antes de delegarlo.
- La actividad del visor procede de los eventos reales de las misiones y se actualiza mientras está abierta. La vista de vídeo de escritorio sigue pendiente.
- El navegador aislado usa Playwright y arrendamientos. Su disponibilidad depende de la instalación de Chromium y de Playwright. La restricción de origen HTTP no constituye un aislamiento de red a nivel de sistema operativo.
- Los Browser Spaces conservan un perfil dedicado. El portal permite iniciar, abrir una URL HTTPS pública, detener y ver capturas periódicas del navegador con arrendamiento vigente. Las operaciones de control requieren aprobación. Cerrar la vista detiene las capturas y conserva el navegador. La sesión se libera al detenerla o al cerrar AXX. Si vence el arrendamiento, se puede liberar desde el portal. Las capturas se mantienen en memoria y no se guardan como evidencia.
- La vista se verificó con Chromium en una prueba controlada. La instalación de Chromium, su disponibilidad en el paquete Windows y la aceptación visual nativa requieren verificación independiente.
- Las misiones respetan el Act responsable y los miembros seleccionados. El proveedor predeterminado es Ollama Cloud. AX Connect requiere selección explícita y mantiene la reserva mínima del 30%. La memoria privada del Act se consulta por ámbito de Space.
- En un Browser Space se puede autorizar guardar el texto visible en `sources/` y compartirlo con el proveedor de la misión. El portal lo solicita mediante una casilla desactivada por defecto. El recibo registra el hash del texto.

## Aceptación de misiones con nube

El script utiliza un perfil Ollama Cloud existente y un directorio nuevo. Ejecuta FORGE, PRISM y SCOUT mediante el motor de misiones y limita cada misión a cuatro llamadas. No inicia AX Connect. Para repetir únicamente una prueba fallida, utilice `--acts SCOUT` o el Act correspondiente. La verificación de artefactos no repite inferencias.

```powershell
python scripts/run-spaces-cloud-acceptance.py --config <providers.json> --provider-name <perfil> --sources <fuentes-publicas> --output <directorio-nuevo>
python scripts/verify-spaces-cloud-artifacts.py <directorio-nuevo>/cloud_missions.json --output <directorio-nuevo>/artifact-verification.json
```

Los resultados corresponden al runtime de fuente. La aceptación del binario instalado, las grabaciones y la calidad semántica requieren comprobaciones adicionales.
- Cua admite invocación semántica en una ventana identificada y arrendada. La aprobación pasa por CommandService y ActionExecutor. No hay sustitución automática por entrada física.

## Cua Driver externo

El aprovisionamiento es opcional y no modifica instalaciones existentes. El script fija Cua Driver 0.76.3 para Windows x64 y verifica los hashes del archivo y del ejecutable. El proyecto Cua conserva su licencia y sus avisos correspondientes. No se incluye el binario en el repositorio ni en el instalador.

```powershell
python scripts/setup-spaces-cua.py --destination <directorio-nuevo> --config <archivo-nuevo-spaces-cua.json>
python scripts/test-spaces-cua-native.py --driver <directorio-nuevo>/cua-driver.exe --output build/spaces-cua-native.json
```

El archivo de configuración se crea únicamente si se indica `--config` y debe ubicarse en el directorio base del runtime de Spaces. También se admiten las variables `AXX_CUA_DRIVER_PATH`, `AXX_CUA_DRIVER_SHA256` y `AXX_CUA_DRIVER_VERSION`. Reinicie AXX después de configurar el controlador. El test nativo abre una ventana de prueba propia y comprueba el archivo resultante.

## Validación pendiente

La prueba de Cua valida una invocación nativa concreta. Las pruebas de concurrencia de doce espacios usan un motor de misiones simulado. La aceptación conjunta con proveedores reales, la visualización de escritorio, los cursores nativos correlacionados, la delegación física por arrastre, los escritorios y hosts remotos, el instalador integrado y PROJECT OMEGA IV completo permanecen pendientes. La integración con Nexus, Hyperdrive y Magic Pen requiere aceptación específica en la revisión empaquetada.
