# Evaluación de Modelos Visuales Especializados (Gate G5)

Evaluación técnica y no destructiva (sin descarga automática de pesos grandes) de los modelos especializados referenciados en DeskDive (`0f887c1902eba29b71bb888ef03df11a0ab44753`) y HuggingFace API el 15 de diciembre de 2026.

---

## 1. `SteelmanLabs/Dexter-1-0.8B` (Local Motor / Grounding VLA)

- **Disponibilidad:** Público en HuggingFace (`SteelmanLabs/Dexter-1-0.8B`, `private=false`, `gated=false`).
- **Base / Arquitectura:** Fine-tune de `Hcompany/Holo-3.1-0.8B` (VLA de Computer Use con caché de tokens visuales globales y fóvea).
- **Licencia:** `apache-2.0` (compatible con AXX).
- **Dependencias en DeskDive (`engine/dexter`):** Python 3.13, PyTorch 2.10+CUDA, `transformers`, `msgpack` sobre WebSocket binario (`ws://127.0.0.1:8765/ws`).
- **Consumo de VRAM reportado por DeskDive (RTX 4090, Torch 2.10+cu128, 1280×800):**
  - Pico medido: **3,078 MiB** (~3.0 GB) por proceso de inferencia; warmup compilado ~2,502 ms; mediana 43.5–72.6 ms (en RTX 4090, no medido localmente en AXX).
- **Análisis en hardware objetivo de AXX:**
  - **PC Principal (i7-14700K, 32 GB RAM, RTX 4060 Ti 8 GB):** Viable en solitario (~3.0 GB VRAM), dejando margen para el renderizado 3D de AXX, pero incompatible con mantener simultáneamente modelos Ollama >4 GB o VLX residente.
  - **Laptop (i7-1255U, 16 GB RAM, Intel Iris Xe, sin GPU NVIDIA CUDA):** No ejecutable vía CUDA/CUDAGraphs; en CPU la latencia supera ampliamente a UIA + RapidOCR + GDI/DIB nativo.

---

## 2. `omlab/VLX-Decide-1.0-2B` (SystemOne / Visual Verification)

- **Disponibilidad:** Público en HuggingFace (`omlab/VLX-Decide-1.0-2B`, `private=false`, `gated=false`).
- **Parámetros / Precisión:** **2,213,241,664 parámetros en BF16** (~4.4 GB en pesos, + módulos `pointer.safetensors` y `readout.safetensors`).
- **Licencia:** `other` (`omai-1.0`, NO Apache-2.0 / MIT). Requiere revisión legal explícita antes de cualquier redistribución o empaquetado comercial.
- **Riesgo de seguridad / Dependencias:** Requiere `trust_remote_code=True` (`configuration_vlx_decide.py`, `modeling_vlx_decide.py`), `flash-linear-attention`, `causal-conv1d 1.7.0` (CUDA 12 / PyTorch 2.10), Triton/Inductor.
- **Consumo de VRAM reportado por DeskDive (RTX 4090, Torch 2.10+cu128):**
  - Pico medido: **5,866 MiB** (~5.7 GB); primer request frío hasta 25,463 ms (sin caché Inductor/Triton) o 993 ms con caché; mediana caliente ~395–403 ms (en RTX 4090, no medido localmente en AXX).
- **Análisis en hardware objetivo de AXX:**
  - **PC Principal (RTX 4060 Ti 8 GB):** `3,078 MiB (Dexter) + 5,866 MiB (VLX) = 8,944 MiB > 8,192 MiB`. **No caben ambos residentes simultáneamente** en 8 GB VRAM. Incluso VLX en solitario deja apenas ~2.3 GB para Windows WDDM + WebView2/Three.js + Ollama.
  - **Laptop (i7-1255U / Intel Iris Xe):** No viable (sin soporte CUDA para `causal-conv1d` ni 5.8 GB VRAM).

---

## 3. Decisión de Integración en AXX HYPERDRIVE

1. **No descargar ni empaquetar pesos automáticamente** de Dexter ni VLX-Decide en el instalador base de AXX.
2. **No ejecutar código remoto no auditado (`trust_remote_code=True`)** por defecto en el runtime principal.
3. **Prioridad operativa demostrada en AXX:**
   - Para localización y verificación rápida en Windows, la cascada **UIA -> RapidOCR local -> Captura nativa Win32 GDI/DIB (p95 = 19.50 ms en i7-1255U)** + `VerificationEngine` determinista supera en latencia, determinismo y consumo de recursos a cargar VLMs pesados para tareas comunes.
4. **Contrato desacoplado (`backend/actions/local_motor.py`):**
   - Se implementa `LocalMotorRouter` como frontera pluggable: primero resuelve vía UIA y OCR local (`smart_pointing`), y solo delega a un motor visual especializado autorizado cuando el `ResourceGovernor` confirma VRAM/hardware suficiente y existe permiso explícito de envío de imagen.
   - Ningún motor visual puede inyectar entrada física directamente; toda propuesta pasa por `HyperdriveActionSpec` -> `Guardian` -> `REFLEX` -> `ActionExecutor` -> `WindowsInput`.
