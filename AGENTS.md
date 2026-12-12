# Axx delivery rules

## Autoría y asistencia de IA

- La autoría de este proyecto pertenece a su creador humano. Las herramientas y modelos de IA pueden asistir con análisis, código, documentación y correcciones, pero no son autores ni coautores y no deben atribuirse crédito de autoría.
- No añadas trailers `Co-authored-by` para modelos, asistentes, proveedores de IA ni cuentas operadas por IA. No añadas sus nombres a créditos de autoría, contribuyentes o propiedad intelectual. Conserva la atribución humana existente y los avisos legales de terceros que correspondan.
- Al crear commits, usa la identidad humana configurada por el propietario; no cambies la configuración Git del usuario. No reescribas ni elimines atribuciones históricas.
- El workflow `Author policy / no-ai-coauthor` rechaza trailers de coautoría y commits que no usen la identidad Git del propietario. Para bloquear la integración, GitHub debe exigir ese estado y firmas verificadas en la rama protegida, sin actores de bypass.
- Esta es una regla obligatoria para agentes y colaboradores y se debe respetar en cada cambio.

- When changing the desktop version, update the manifests and README with `python scripts/release.py sync --version X.Y.Z`. Do not edit version fields independently.
- The user's standing instruction is to update the installed app and its published Windows download whenever the desktop version changes. A source push alone does not complete delivery.
- Follow `docs/RELEASING.md`: build, install and verify, push the source, then publish with the verified receipts. Keep existing native visual and functional acceptance checks. Report any blocked step explicitly.
- Never label an artifact published before GitHub confirms its asset hash. Do not overwrite an existing release asset with different bytes; use a new version.
- Keep Android's version independent. Report Android build, installation and physical validation separately.
- Preserve local changes, credentials, settings and the existing 3D interface. Never publish user voice samples, model weights or runtime state.

# Permanent desktop/phone compatibility and design protocol

- Follow `docs/mobile/COMPATIBILITY-PROTOCOL.md` for every desktop or phone update. Keep the current approved appearance; `mobile/design-baseline.json` protects shared desktop styles, phone home, themes and avatar rendering. Do not refresh its hashes merely to pass a check. A visual change needs explicit user authorization and recorded regression review.
- Keep `/v1` backward compatible: retain existing routes, methods, scopes and required payload meanings; add optional response fields/capabilities. A breaking change needs a separately supported API and a documented migration. Never clear pairing, credentials, grants, drafts or pending operation IDs to repair compatibility.
- Run `python scripts/validate_companion.py --output build/companion-validation.json` on the final integrated source. `release.py publish` requires `--companion-result` pointing to that matching successful receipt, including for `--dry-run`. A stale, incomplete or failed receipt blocks publication.
- Keep desktop and Android versions independent. Rebuild phone assets from the current desktop renderer, preserve Android application ID/signing identity, and advance its versionCode for a new Android release. Source/browser checks do not replace APK hash/signature verification, installation or physical acceptance.
- Use `docs/mobile/SCREEN-STUDY-20261029.md` when adding a device/window class. Extend the matrix and native acceptance for new panes and hardware; do not label untested iPhones, foldables, screen sizes or accessibility modes supported. Preserve the existing layout while adding adaptation rules.
- During coordinated delivery, use one owner for version changes, builds, installation and publication. Do not stage, overwrite or publish another task's changes or private evidence indiscriminately.

# Magic Pen universal quality

- For changes to Magic Pen generation, geometry, component recipes, simulation, rendering or export, read `.agents/skills/magic-pen-universal-quality/SKILL.md` and its relevant specialized references. These development skills do not replace executable runtime capabilities.
- Preserve the V10 regression baseline and its unresolved defects. Do not label fixed benchmark constructors or AI-generated titles as unseen object generation.
- Keep reusable skills and recipes separate from complete object layouts. Bind quality receipts and visual/export evidence to the exact scene revision and hash; UNKNOWN is not PASS. A valid scene or GLB alone does not establish professional quality.
- Maintain master geometry independently from hardware-specific display LOD. Preserve IDs, references, materials, connections, history and settings during edits.
- `MAGIC PEN — OMNI PROFESSIONAL` is the current development candidate; the earlier Universal Professional preset remains historical. Do not activate, install or publish OMNI until unseen-domain evidence, native acceptance and the user's visual approval exist.

## AXX Fluid Expressive

Antes de cambiar una superficie, interacción visual, material, animación o layout, leer `.agents/skills/axx-graphics-standard/SKILL.md`, `docs/design-system/GRAPHICS-STANDARD.md` y `docs/design-system/acceptance.json`. El estándar se aplica independientemente del modelo o proveedor.

- Construir sobre las autoridades actuales: `Axx.prefs`, `Axx.appearance`, `Axx.interfaceTheme`, `Axx.icons`, `Axx.materials`, `Axx.motion`, `Axx.motionStudio`, `Axx.graphics`, `Axx.performance` y `Axx.contextualProfiles`. No duplicar preferencias, tokens, renderers, registros de superficies ni ejecución de acciones.
- El Design Lab navega por `Axx.FEATURES`, presenta los `#view-*` reales, selecciona componentes del DOM y pausa acciones de producto mientras edita. No copiar simulaciones, datos ni acciones del HTML de referencia.
- En el radial espacial, conserva el avatar, la órbita, los hit targets, las acciones y sus nombres accesibles; usa círculos tonales en reposo y una forma de rectángulo redondeado en foco/selección. En Notch, hereda las preferencias existentes y limita el reproductor flotante dentro de su panel real, manteniendo el contenido desplazable.
- Mantener la identidad del avatar, comportamiento, datos, compatibilidad `/v1`, Companion, autoría humana y reglas de entrega existentes. Las referencias artísticas nunca autorizan cambios funcionales.
- Comparar capturas del mismo estado y viewport; revisar accesibilidad, movimiento reducido, rendimiento, layouts pequeños y grandes. Registrar comandos, resultados, límites y rutas de evidencia. `UNKNOWN` o `BLOCKED` nunca es `PASS`; no actualizar baselines sin revisión documentada.
