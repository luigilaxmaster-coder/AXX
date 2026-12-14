# Genesis Evolution: investigación de componentes

Estado: investigación inicial; ninguna fuente externa se ha incorporado ni se ha ejecutado. Las decisiones no acreditan compatibilidad o rendimiento.

| Proyecto y revisión inspeccionada | Licencia observada | Decisión | Componentes y límites |
|---|---|---|---|
| [OpenEvolve](https://github.com/algorithmicsuperintelligence/openevolve/tree/ec2f40ff47d6f463cd0685c8e4484b1baa49010e) `ec2f40ff47d6f463cd0685c8e4484b1baa49010e` | Apache-2.0 | ADAPT | Selección por diversidad y checkpoints sobre EvolutionEngine. `openevolve/database.py` y `controller.py`; su evaluador ejecuta Python y un timeout de hilo no garantiza detención ni aislamiento. No incorporar su router ni ejecutor. |
| [Reflexio](https://github.com/ReflexioAI/reflexio/tree/d556acf0645796939c010cf8c8a3fe5e7b4c5b68) `d556acf0645796939c010cf8c8a3fe5e7b4c5b68` | Apache-2.0 | ADAPT | Procedencia y versiones de política de `server/services/playbook/input_capture.py` y `publication.py` para ActionLearning y SkillMemory. Python >=3.12; evitar servidor y proveedor paralelos. |
| [EverOS](https://github.com/EverMind-AI/EverOS/tree/6ddd19030e416fd4dcfcd42044163a3d14de038d) `6ddd19030e416fd4dcfcd42044163a3d14de038d` | Apache-2.0 | ADAPT | Límites y recuperación de cola, invalidación e índices reconstruibles: `src/everos/service/memory/_queue_steps.py`, `_delete.py`, `infra/persistence/lancedb/backend.py`. Mantener autoridad de memoria AXX; no requerir LanceDB. |
| [AutoResearch](https://github.com/karpathy/autoresearch/tree/228791fb499afffb54b46200aca536f79142f117) `228791fb499afffb54b46200aca536f79142f117` | Sin archivo LICENSE observado en esta revisión | REIMPLEMENT | Separación de área modificable, evaluador fijo y presupuesto descrita en `program.md`; no copiar código sin licencia. El entrenamiento original requiere Torch/CUDA y queda fuera de esta integración. |
| [AutoResearch MLX](https://github.com/trevin-creator/autoresearch-mlx/tree/766a25ff22afa799efd8d0aa450a4348e4749df2) `766a25ff22afa799efd8d0aa450a4348e4749df2` | MIT | REIMPLEMENT | `rigor.py` utiliza muestras repetidas y comparación bootstrap; el descarte tras una sola muestra no demuestra inferioridad. No instalar MLX en Windows. |

Los clones de investigación permanecen separados del árbol de producto. Las dependencias de estos proyectos no se han añadido. La prueba de signo pareada incorporada al motor AXX es una implementación propia y no implica que las muestras sean independientes ni que una mejora estadística pruebe seguridad o calidad general.
