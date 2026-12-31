# Revisión independiente de cadena de suministro de PRESENCE

Revisión del 18 de diciembre de 2026 sobre `4861d2b3d01c5aa9555cf945c6e6e1d750119186`, en el worktree `presence-independent-audit/axx2`. Las lecturas de artefactos existentes se hicieron en el checkout de convergencia. No se construyó, ejecutó, instaló, renombró ni restauró ningún binario AXX. No se modificaron Defender, exclusiones, entornos de paquetes ni certificados.

## Estado comprobado

El preflight de solo lectura, recogido a las 14:01:32 UTC, observó Defender activo, firmas `1.467.57.0`, cero amenazas AXX activas y diez detecciones históricas relacionadas. `microsoft_review` permanece `NOT_VERIFIED`. La remediación registrada y un estado actual sin amenaza activa no establecen que una muestra sea benigna ni resuelven el incidente `Trojan:Win32/Bearfoos.A!ml`.

La entrega ejecutable sigue pendiente de la investigación y resolución del incidente según el mandato del propietario. Esta revisión no aporta un veredicto de Microsoft ni autoriza ejecutar copias alternativas. El mecanismo oficial para someter una muestra y sus antecedentes es [Microsoft Security Intelligence](https://www.microsoft.com/en-us/wdsi/filesubmission). Deben conservarse el identificador de envío, el hash de la muestra exacta y la respuesta oficial cuando existan.

## Hallazgos y correcciones

| ID | Prioridad | Hecho reproducido en la base | Cambio o trabajo pendiente |
| --- | --- | --- | --- |
| SC-01 | Alta | `src-tauri/Cargo.lock` y `src-tauri/build.rs` quedaban fuera del inventario de fuentes tanto de build como de publicación. La compilación Tauri no fijaba el lock en el runner. | Ambos archivos se incorporaron al inventario. Tauri pasa `--locked` a Cargo mediante `tauri build --bundles nsis -- --locked`. |
| SC-02 | Alta | El build registraba un árbol sucio sin rechazarlo. Los recibos de build e instalación no tenían que identificar la misma revisión limpia. | El build exige árbol limpio al principio y al final. Publicación exige el mismo commit limpio en ambos recibos y el HEAD exacto de build, también en `--dry-run`. |
| SC-03 | Alta | La validación de publicación enlazaba el backend instalado, pero no el SHA de `installed-runtime.json` con el ejecutable nativo de `installed-files.json` y sus bytes actuales. | Se exige un único artefacto `Axx.exe`, prueba instalada coincidente y hash actual. Solo se admite igualdad de bytes o la transformación exacta del marcador NSIS ya reconocida por el verificador existente. |
| SC-04 | Alta | El instalador se ejecutaba tras comparar su hash, sin consultar el estado actual de Defender. | Preflight de solo lectura anterior a `Start-Process`. Falla ante protección inactiva, observación inaccesible o amenaza AXX/Bearfoos activa. Conserva el número de detecciones históricas y no les atribuye resolución. |
| SC-05 | Media | Los requisitos Python de Computer Use, móvil y conversión no formaban parte del inventario de entrega ni de los insumos de reutilización del backend. | Se añadieron los requisitos utilizados y el requisito de MCP a ambos inventarios. Los scripts de instalación, verificación y publicación también quedan vinculados por hash al build nuevo. |
| SC-06 | Alta | Los siete recibos históricos 0.36.0 usan rutas de salida compartidas. En las rutas declaradas, los builds 1–6 conservan solo un artefacto coincidente de cuatro. El build 7 conserva tres de cuatro. `Axx.exe` no estaba disponible. | La evidencia histórica no permite recuperar esos bytes ni revalidar sus builds. Pendiente conservar salidas independientes de futuras builds, incluida la muestra exacta enviada a Microsoft. No se sobrescribieron recibos ni artefactos durante esta revisión. |
| SC-07 | Media | El entorno Python contiene 283 distribuciones. Hay 26 declaraciones directas de requisitos con `==`, sin hashes de archivo ni lock transitivo completo. PyInstaller y sus hooks no tienen una fijación de versión comprobada por el script principal. | Pendiente entorno de build aislado, lock transitivo con hashes y recibo del toolchain. No se alteró el entorno compartido ni se descargaron herramientas. |

La restricción de revisión exacta invalida recibos antiguos para una publicación nueva. Los recibos históricos se conservan como evidencia. Una reconstrucción final deberá incluir estas correcciones ya confirmadas en Git. La instalación conserva el formato anterior de recibos y añade el preflight, sin migrar datos de usuario.

## Dependencias y empaquetado

| Ecosistema | Verificación realizada | Límite |
| --- | --- | --- |
| Rust de escritorio | 435 paquetes en `Cargo.lock`. Todas las fuentes externas registradas corresponden a crates.io y todas sus entradas de registry tienen checksum. | No se hizo una auditoría CVE ni se verificaron todos los bytes de los crates de la caché. El checksum del lock no es una evaluación de comportamiento. |
| Rust de dictado | 21 paquetes en su lock independiente, con las mismas comprobaciones de origen y checksum. El build ya utilizaba `--locked`. | No se recompiló ni ejecutó el worker. |
| npm de escritorio | 45 entradas en el lock, sin registros extranjeros ni integridades faltantes para paquetes descargados. `esbuild` declara un script de instalación. | No se ejecutaron scripts de dependencias ni una auditoría de vulnerabilidades del registro. En la continuación: DOMPurify fijado a `3.5.0` por override y lockfile reproducible (GHSA-hrxw-jjj6-2g2j / CVE-2026-144292, `< 3.5.0`). Monaco 0.57.0 no importa el paquete npm: empaqueta su propia copia 3.4.15, que el override no alcanzaba. `scripts/prepare-monaco.cjs` resuelve ahora ese módulo a la versión fijada, exige su versión en el bundle y borra salidas de builds anteriores. `scripts/test_sanitizer.py` comprueba el payload de reanálisis y la versión del bundle generado. Monaco no usa `SAFE_FOR_TEMPLATES` ni `IN_PLACE`. |
| npm de Companion | 99 entradas en el lock, sin registros extranjeros ni integridades faltantes para paquetes descargados. Sin scripts de instalación declarados en el lock. | No se regeneró ni instaló un APK. |
| Python | Lectura de metadatos del entorno. Versiones observadas de Pillow, pypdf, qrcode, cryptography, CadQuery, Faster Whisper, CTranslate2, Tokenizers, PyAV y Claude Agent SDK coinciden con sus requisitos directos. PyInstaller observado `6.22.3`, hooks `2026.8`. | Sin auditoría CVE transitiva, reconstrucción aislada ni verificación de procedencia de cada wheel instalado. |
| Backend empaquetado | `backend_bundle.py verify` comprobó las 2.724 entradas de la build 0.36.0-7 frente a su manifiesto SHA-256 `dd5ccebc7b7c8bb9b5bbb6711252e93d74f4a3f7418d2891d8a62aca41e83c00`. No hay extensiones de pesos prohibidas en ese inventario. | Prueba de integridad de bytes frente a un recibo local. No equivale a análisis antimalware, a un SBOM de todos los módulos enlazados ni a firma de procedencia. |
| ai-memory | El archivo de este checkout coincide con el SHA-256 `c2ba1391a763e3d68e2b1cb10677f428934d1f54ddf066103c6a9dbea372dc11` del manifiesto de dependencia v3.1.1. | Se comprobó contra el manifiesto local. No se descargó nuevamente el upstream ni se ejecutó el archivo. |

El backend se empaqueta como PyInstaller onedir, con `upx=False` y `strip=False`. La configuración NSIS usa `currentUser` y zlib. El hook de reemplazo limita la limpieza al directorio generado `_internal`, comprueba enlaces y consulta Restart Manager sin terminar procesos. La especificación de PyInstaller usa listas explícitas de datos y excluye pesos. El inventario incluye Node y scripts de instalación del driver de Playwright, además de los workers UIA y el configurador opcional FreeLLM. Su presencia no acredita su ejecución ni explica por sí sola la detección.

El CSP de Tauri permanece deshabilitado en la base. Esta superficie necesita una revisión funcional separada, especialmente para contenido externo, importación de recursos y acceso a comandos nativos. No se impuso una política CSP sin probar compatibilidad.

## Firma y límites del preflight

No se ha creado una excepción, una allowlist ni un certificado local que simule un veredicto oficial. El preflight consulta el estado del producto antivirus y de las amenazas. No escanea el instalador, no valida Authenticode y no resuelve el historial. Con el incidente conocido pendiente, el responsable de integración mantiene la entrega en espera aunque el preflight actual permita continuar.

La [referencia oficial de la CLI Tauri](https://v2.tauri.app/reference/cli/) y el `build --help` local de la CLI fijada `2.12.3` admiten argumentos del runner después de `--`. La ayuda también documenta `--no-binary-patching` para conservar firmas existentes. Esa opción no se activó. La firma legítima futura requiere verificar tanto el ejecutable empaquetado como el instalado y el instalador final. Cambiar el marcador o recompilar para obtener un hash no detectado no resuelve el veredicto de la muestra anterior.

## Pruebas y evidencias

- `python -m unittest discover -s scripts -p test_release.py -q` pasó 29 pruebas. Incluye revisión sucia, commit contradictorio, sustitución del ejecutable, cambio de lock/build.rs, diferencia fuera del marcador e integridad del bundle.
- `python -m unittest discover -s scripts -p test_windows_security_preflight.py -q` pasó seis pruebas con sustitutos inertes de los cmdlets en un proceso aislado. Incluye protección inactiva, consulta fallida, Bearfoos activo sin rutas, correlación por ThreatID, historial remediado y amenaza ajena.
- `test_verify_installed_files.py` pasó diez pruebas. `test_backend_bundle.py` ejecutó diez pruebas con una omitida.
- `python scripts/release.py check` pasó para `0.36.0`. No se cambió la versión.
- `git diff --check` pasó sobre los cambios revisados.

Los registros locales están en `build/independent-security/` bajo `supply-chain-static.json`, `backend-bundle-verification.log`, `defender-install-preflight-observation.json`, `release-tests.log` y `security-preflight-tests.log`. El JSON estático conserva las rutas y hashes declarados y actuales de los siete recibos. Ese directorio permanece fuera de Git.

Estos resultados acreditan controles de entrega y regresiones de fuente. Permanecen pendientes el veredicto oficial del incidente, el análisis de la muestra exacta no disponible, firmas verificables, reconstrucción final, instalación, aceptación nativa, rendimiento y aceptación física del Companion.
