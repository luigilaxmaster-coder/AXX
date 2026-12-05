# Contratos OMNIS: propuestas y contrato de fuente vigente

`runtime-context-binding.schema.json` describe la referencia real del incremento
02: ámbito, contexto y dependencias. Su validación contra datos producidos por
el runtime está en `backend/tests/test_omnis_context.py`. No concede permisos.

Los seis contratos originales indicados a continuación conservan su carácter
propuesto; no se sustituyeron silenciosamente por el envelope RuntimeEvent v1.
JSON Schema 2020-12, seis envelopes y ejemplos sintéticos. No son APIs implementadas. Los esquemas prueban forma, no autoridad, causalidad, digest, expiración, semántica o referencias. G1 debe validar además identidad y grants en servidor, timestamps coherentes, geometría y vida útil, consistencia de referencias, transiciones, tipos de evento y datos por tipo, hashes canónicos, presupuesto, evidencia independiente (provider_report nunca basta para satisfied), revocación y unicidad en DB. `frame_ref` es efímero y no persistible por defecto; debe ser null en metadata_only. Ningún ejemplo contiene datos reales. Los digests de ejemplo son marcadores sintéticos, no hashes de artefactos.
