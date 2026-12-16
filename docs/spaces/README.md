# AXX Spaces — estado de desarrollo

## Alcance disponible

- Doce espacios lógicos persistentes, creación idempotente, estados y equipos con miembros definidos.
- El portal del Notch permite seleccionar un espacio, preparar recursos, iniciar una misión y solicitar pausa, reanudación o cancelación.
- Los archivos y proyectos se copian a un directorio propio con verificación SHA-256. Los proyectos usan manifiestos por bloques de 4 MiB con SHA-256 por bloque y límites acotados de 4096 entradas, 512 MiB por archivo y 512 MiB por proyecto; las copias verifican espacio libre con reserva mínima de 256 MiB, admiten reanudación por bloques verificados y validan el manifiesto completo antes y después de copiar. Se excluyen entradas ocultas, dependencias, directorios de credenciales y extensiones de claves conocidas. El recibo indica cuántas entradas se excluyeron. Revise el contenido antes de delegarlo.
- La actividad del visor procede de los eventos reales de las misiones y se actualiza mientras está abierta. Los escritorios X11 ofrecen capturas periódicas del framebuffer.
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

## Escritorios X11 y hosts remotos

Desktop Space usa un servidor Xvfb y Openbox por sesión, dentro de un espacio de nombres de usuario y montaje de Linux. No abre puertos X11 ni usa la entrada física de Windows. Oculta `/mnt` y `/home` dentro del espacio de nombres. Es aislamiento gráfico, no una máquina virtual ni una frontera de seguridad completa. El usuario de Linux conserva los permisos que tenga sobre otros recursos accesibles. Use una cuenta dedicada sin privilegios y sin datos sensibles.

El aprovisionamiento es explícito. En Ubuntu x86-64, ejecute `scripts/provision-spaces-x11.sh` desde la distribución con permisos para descargar paquetes. El script descarga paquetes verificados por APT a un directorio nuevo en `/var/tmp`, los extrae allí y guarda sus hashes. No instala paquetes del sistema. Requiere que Ubuntu permita espacios de nombres de usuario y montajes overlay. No ejecute sesiones con la cuenta root.

Configure `spaces-x11.json` en el directorio base de datos de AXX con los campos `runtime` (ruta devuelta por el script), `distro` (nombre de WSL) y `user` (cuenta Linux sin privilegios). La sesión requiere aprobación para iniciar, abrir aplicaciones, enviar entrada, transferir o detener. El visor se actualiza mientras está abierto. La entrada se rechaza si cambió la imagen observada. Una entrada enviada queda con resultado incierto hasta que se verifica su efecto. Las sesiones vencen como máximo al terminar el arrendamiento de una hora. La carpeta del espacio y sus archivos se conservan. Tras un cierre inesperado, use Reconciliar y detenga la sesión antes de liberarla.

Para Remote Space se admite un host Ubuntu x86-64 previamente preparado y accesible por OpenSSH. Registre el dispositivo mediante la autoridad de continuidad existente como `remote_worker`, con el alcance `spaces.desktop`. En `spaces-remote.json` asocie su identificador a `host`, `port`, `user`, `identity_file`, `known_hosts`, `runtime` y `epoch`. Los dos archivos SSH deben ser locales y el archivo de hosts debe contener la clave del servidor verificada por el propietario. El transporte exige esa clave, autenticación de clave pública y una pareja vigente. Cambiar el archivo de claves de host invalida el vínculo activo. No se crean hosts ni se habilitan contraseñas automáticamente.

La transferencia requiere archivos preparados de hasta 4 MiB. Comprueba SHA-256 en origen y destino y evita sobrescribir archivos distintos. El listado y la exportación admiten archivos regulares en la carpeta de trabajo del escritorio. Las exportaciones quedan registradas en `exports/` del Space. Las carpetas completas requieren preparación y transferencia individual de archivos.

Las pruebas nativas se ejecutan con una configuración local explícita y un directorio nuevo de recibos.

```powershell
python scripts/test-spaces-desktop-native.py --config <spaces-x11.json> --output <recibo-nuevo.json>
python scripts/test-spaces-remote-loopback.py --runtime <ruta-linux> --dependencies <paramiko-aislado> --output <recibo-nuevo.json>
```

La segunda prueba utiliza SSH real con una clave fijada y un servidor de prueba en bucle local. No acredita un equipo remoto físico. Paramiko es una dependencia opcional exclusiva del test. La aplicación utiliza OpenSSH de Windows.

## Validación pendiente

La prueba de Cua valida una invocación nativa concreta. Las pruebas de concurrencia de doce espacios usan un motor de misiones simulado. La aceptación conjunta con proveedores reales, los cursores nativos correlacionados, la delegación física por arrastre, un host remoto físico, el instalador integrado y PROJECT OMEGA IV completo permanecen pendientes. La integración con Nexus, Hyperdrive y Magic Pen requiere aceptación específica en la revisión empaquetada.
