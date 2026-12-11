# Procedencia y licencias del incremento Genesis

El repositorio AXX declara MIT. El [registro upstream](./GENESIS_UPSTREAM_LOCK.json) identifica las revisiones consultadas. El incremento usa referencias y cambios propios dentro de AXX.

- La documentación de Sculta declara GPL-3.0-or-later. La revisión de distribución de un binario, módulo WASM o integración enlazada queda pendiente para una revisión concreta. [Licencia de Sculta](https://github.com/wrong-nebula/sculta/blob/00e82449f6bc806a746f0d839e329c84250fed1c/LICENSE)
- El monorepo Cua declara MIT para partes del SDK y Driver. Spaces, Driver Bench y componentes opcionales tienen condiciones propias. Antes de distribuir un componente, fijar su subárbol, versión, avisos y dependencias transitivas. [Documentación de licencias Cua](https://github.com/trycua/cua/tree/80ad95ff29567a2669006f2e8ac374b70ea2514d#license)
- Los casos públicos de Jarvis se usan como referencia de aceptación. Para OpenBot, distinguir el repositorio público de los servicios de inteligencia licenciados por separado. [Casos Jarvis](https://www.getjarvis.eu/use-cases) · [OpenBot](https://github.com/CopilotKit/OpenBot/tree/067c1341c721ecf01f7eabb4bc255a5e37caf24c)
- Atlas e HI Harness declaran Apache-2.0. Preservar licencia, procedencia y avisos aplicables si una revisión futura adopta código. [Atlas](https://github.com/esoteria-hq/atlas/tree/7beccd929f5d0eec7685d2b420d08ca7dfb30b40) · [HI Harness](https://github.com/hi-harness/hi-harness/tree/c8df84003ff9006dc011d5e1c566a3d5d67c8f52)

El SBOM de fuentes declara dependencias identificables en los locks de JavaScript y Rust y los requisitos fijados de Python. El manifiesto del empaquetado Windows y sus avisos verifican los bytes concretos del candidato. La procedencia de binarios y modelos opcionales se acredita por sus recibos individuales.
