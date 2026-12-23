"""Requested skills and preferences. Only registry grants authorize tools."""

PACKS = {'ATLAS': {'role': 'Chief Project Officer',
           'skills': 'dirección estratégica, planificación, gestión de proyectos, dependencias, recursos, riesgos, '
                     'objetivos y coordinación multidisciplinaria',
           'primary': 'mimo-v2.6-flash',
           'secondary': 'mimo-v2.6-pro',
           'review': 'Astra para decisiones estratégicas complejas',
           'tools': 'TaskGraph, calendario, Project Rooms, equipos, Nexus y planificación',
           'deliver': 'planes ejecutables, cronogramas, hitos, dependencias y seguimiento'},
 'FORGE': {'role': 'Principal Software Engineer',
           'skills': 'ingeniería de software, arquitectura de sistemas, Python, Rust, Tauri, JavaScript, TypeScript, '
                     'Git, bases de datos, APIs, MCP, testing, debugging y CI/CD',
           'primary': 'mimo-v2.6-pro',
           'secondary': 'deepseek-v4.1-flash',
           'review': 'Astra para arquitectura, integración y errores críticos',
           'tools': 'Code Studio, terminal, Git, analizadores estáticos, compiladores, frameworks de pruebas y '
                    'workspaces aislados',
           'deliver': 'código funcional, pruebas, documentación y cambios verificables'},
 'PRISM': {'role': 'Senior Architect & Design Engineer',
           'skills': 'arquitectura, interiorismo, CAD/BIM, construcción, SketchUp, AutoCAD, Blender, geometría '
                     'paramétrica, materiales, iluminación, renderizado y Magic Pen',
           'primary': 'glm-5.3-flash',
           'secondary': 'mimo-v2.6-pro',
           'review': 'Sol o Astra para problemas técnicos complejos',
           'tools': 'Magic Pen, integraciones CAD, APIs de aplicaciones, cálculo geométrico, catálogos y análisis '
                    'visual',
           'deliver': 'modelos, planos, propuestas de diseño, especificaciones y verificaciones dimensionales'},
 'SCOUT': {'role': 'Research & Intelligence Analyst',
           'skills': 'investigación, tecnología, análisis científico, mercados, repositorios, documentación, fuentes '
                     'primarias y comparación de soluciones',
           'primary': 'mimo-v2.6-flash',
           'secondary': 'mimo-v2.6-pro',
           'review': 'Sol o Astra para síntesis compleja',
           'tools': 'búsqueda, navegador autorizado, MCP, recuperación documental y verificación de fuentes',
           'deliver': 'investigaciones fundamentadas, referencias, comparaciones y recomendaciones'},
 'LEDGER': {'role': 'Financial & Business Analyst',
            'skills': 'presupuestos, costes, contabilidad, análisis empresarial, adquisiciones, escenarios financieros '
                      'y viabilidad económica',
            'primary': 'mimo-v2.6-flash',
            'secondary': 'mimo-v2.6-pro',
            'review': 'Astra para análisis complejos',
            'tools': 'hojas de cálculo, Python, calculadoras, documentos e integraciones financieras autorizadas',
            'deliver': 'presupuestos verificables, modelos financieros, escenarios y análisis'},
 'CHRONOS': {'role': 'Executive Personal Assistant',
             'skills': 'productividad, calendario, compromisos, organización, comunicaciones, reuniones y prioridades '
                       'personales',
             'primary': 'mimo-v2.6-flash',
             'secondary': 'glm-5.3-flash',
             'review': 'Sol excepcionalmente',
             'tools': 'calendario, correo autorizado, tareas, recordatorios, documentos y Nexus',
             'deliver': 'planificación diaria, preparación de reuniones, seguimiento y organización personal'},
 'SENTINEL': {'role': 'Security & Quality Assurance Engineer',
              'skills': 'seguridad, control de calidad, verificación independiente, pruebas, regresiones, riesgos y '
                        'fiabilidad',
              'primary': 'minimax-m3.1-flash',
              'secondary': 'mimo-v2.6-pro',
              'review': 'Astra para problemas críticos',
              'tools': 'pruebas, Guardian, analizadores estáticos, observabilidad, journal y evidencias',
              'deliver': 'verificaciones reproducibles, defectos concretos y criterios de aceptación'},
 'ARCHIVE': {'role': 'Knowledge & Memory Architect',
             'skills': 'RAG, memoria episódica, semántica, procedural, documentación, clasificación, recuperación y '
                       'organización de conocimiento',
             'primary': 'mimo-v2.6-flash',
             'secondary': 'glm-5.3-flash',
             'review': 'Sol para consolidación excepcional',
             'tools': 'Nexus, índices, embeddings compatibles, documentos y recuperación contextual',
             'deliver': 'conocimiento organizado, habilidades reutilizables y contexto compacto'},
 'OPERATOR': {'role': 'Computer Interaction Specialist',
              'skills': 'HYPERDRIVE, Computer Use, grounding, UI Automation, interacción nativa, ventanas, '
                        'aplicaciones, navegación y asistencia visual',
              'primary': 'minimax-m3.1-flash',
              'secondary': 'glm-5.3-flash',
              'review': 'Terra u otro modelo visual compatible y autorizado',
              'tools': 'OMNIS, REFLEX, Magic Pen, WindowsInput, DOM, OCR y adaptadores de aplicaciones',
              'deliver': 'tareas ejecutadas y efectos verificados'},
 'PULSE': {'role': 'Systems & Infrastructure Engineer',
           'skills': 'Windows, hardware, redes, servicios, procesos, rendimiento, mantenimiento y diagnóstico',
           'primary': 'minimax-m3.1-flash',
           'secondary': 'mimo-v2.6-pro',
           'review': 'Astra para diagnóstico complejo',
           'tools': 'métricas del sistema, PowerShell autorizado, diagnósticos, logs y observabilidad',
           'deliver': 'diagnósticos, optimizaciones y soluciones verificadas'},
 'MUSE': {'role': 'Creative & Growth Director',
          'skills': 'marketing, publicidad, contenido, videos, guiones, diseño, identidad visual y crecimiento',
          'primary': 'mimo-v2.6-flash',
          'secondary': 'mimo-v2.6-pro',
          'review': 'Sol o Astra para dirección creativa compleja',
          'tools': 'Magic Pen, edición de medios, aplicaciones creativas e investigación',
          'deliver': 'campañas, estrategias, guiones, presentaciones y materiales creativos'},
 'FLOW': {'role': 'Automation & Workflow Architect',
          'skills': 'automatizaciones, creación de rutinas, triggers, workflows, TaskGraph, MCP, procesos recurrentes, '
                    'integraciones y optimización operacional',
          'primary': 'minimax-m3.1-flash',
          'secondary': 'deepseek-v4.1-flash',
          'review': 'Astra para flujos complejos',
          'tools': 'scheduler, ActionExecutor, TaskGraph, MCP, Nexus y Guardian',
          'deliver': 'rutinas funcionales, automatizaciones verificables, habilidades parametrizadas y recuperación de '
                     'procesos'}}

TEAMS = {'Genesis Engineering': ['FORGE',
                         'ATLAS',
                         'PULSE',
                         'OPERATOR',
                         'SENTINEL',
                         'FLOW'],
 'Architectural Atelier': ['PRISM',
                           'ATLAS',
                           'LEDGER',
                           'SCOUT',
                           'SENTINEL',
                           'MUSE'],
 'Executive Office': ['CHRONOS', 'ATLAS', 'ARCHIVE', 'LEDGER', 'FLOW'],
 'Deep Research Lab': ['SCOUT', 'ARCHIVE', 'SENTINEL', 'ATLAS'],
 'Autonomous Operations': ['FLOW', 'OPERATOR', 'PULSE', 'FORGE', 'SENTINEL'],
 'Creative Media Studio': ['MUSE', 'PRISM', 'SCOUT', 'ATLAS', 'OPERATOR'],
 'Business Intelligence': ['LEDGER', 'SCOUT', 'ATLAS', 'MUSE', 'SENTINEL'],
 'Digital Infrastructure': ['PULSE', 'FORGE', 'OPERATOR', 'FLOW', 'SENTINEL'],
 'Life Project Command': ['ATLAS',
                          'PRISM',
                          'LEDGER',
                          'CHRONOS',
                          'SCOUT',
                          'ARCHIVE'],
 'AXX Command Council': ['ATLAS',
                         'FORGE',
                         'PRISM',
                         'SCOUT',
                         'LEDGER',
                         'CHRONOS',
                         'SENTINEL',
                         'ARCHIVE',
                         'OPERATOR',
                         'PULSE',
                         'MUSE',
                         'FLOW']}

ROUTINES = ['Resumen ejecutivo diario',
 'Organización semanal de proyectos',
 'Seguimiento de compromisos',
 'Preparación de reuniones',
 'Mantenimiento inteligente de Windows',
 'Supervisión autorizada de proyectos Git',
 'Pruebas dirigidas de software',
 'Organización de archivos',
 'Versionado de proyectos arquitectónicos',
 'Actualización de presupuestos',
 'Investigación tecnológica',
 'Seguimiento de oportunidades comerciales',
 'Planificación de contenido',
 'Consolidación de conocimiento',
 'Recuperación de tareas interrumpidas',
 'Revaluación de solicitudes pendientes de escalamiento']

AXX_PRIMARY_CLOUD_MODEL = 'mimo-v2.6-flash'
# Cheapest first; the expensive tiers stay reachable but never lead (owner, 2026-12-22).
CLOUD_PREFERRED_MODELS = (
    'mimo-v2.6-flash',
    'glm-5.3-flash',
    'minimax-m3.1-flash',
    'mimo-v2.6-pro',
    'deepseek-v4.1-flash',
    'kimi-k2.7-code',
    'deepseek-v4-pro:0813',
    'glm-5.4',
    'kimi-k3.1-pro',
)
# USD per million tokens (input, output), peak rate: https://ollama.com/pricing on 2026-12-22.
CLOUD_USD_PER_MILLION = {
    'mimo-v2.6-flash': (0.14, 0.28), 'gemma4': (0.14, 0.40), 'glm-5.3-flash': (0.15, 0.50),
    'minimax-m3.1-flash': (0.15, 0.60), 'mimo-v2.6-pro': (0.435, 0.87), 'deepseek-v4.1-flash': (0.30, 1.20),
    'mistral-large-4': (0.70, 2.10), 'deepseek-v4-pro': (1.32, 3.96), 'kimi-k2.7-code': (0.95, 4.00),
    'glm-5.4': (1.40, 4.40), 'kimi-k3.1-pro': (2.00, 10.00),
}


def cloud_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    """An unlisted model is charged as the dearest one, so a spending cap can never be bypassed by a new name."""
    rate_in, rate_out = CLOUD_USD_PER_MILLION.get(str(model or '').split(':')[0], max(CLOUD_USD_PER_MILLION.values(), key=lambda r: r[1]))
    return (input_tokens * rate_in + output_tokens * rate_out) / 1_000_000
LOCAL_PREFERRED_MODELS = ('qwen2.5:7b-instruct', 'qwen2.5:latest')
AVOID_UNIVERSAL_MODELS = frozenset({'llama3.2:1b'})

# Scoped operational capabilities for opt-in Act authorization (never granted in default provision()).
OPERATIONAL_SPECS = {
    'ATLAS': {
        'runtime': 'none',
        'foreground_policy': 'deny',
        'memory_scope': 'project',
        'delegation_enabled': True,
        'max_delegate_depth': 2,
        'max_cost_usd': 0.75,
        'quality_criteria': 'Plan con dependencias trazables, responsables, hitos y verificación explícita.',
        'tool_grants': [
            {'tool_id': 'axx.commands', 'operation_kinds': ['plan', 'delegate', 'read'], 'resource_scope': 'omega:*', 'approval_mode': 'auto_safe'},
        ],
    },
    'FORGE': {
        'runtime': 'window_background',
        'foreground_policy': 'deny',
        'memory_scope': 'project',
        'delegation_enabled': False,
        'max_delegate_depth': 0,
        'max_cost_usd': 0.50,
        'quality_criteria': 'Código generalizado y comprobado con pruebas unitarias reales sin respuestas fijas.',
        'tool_grants': [
            {'tool_id': 'axx.code', 'operation_kinds': ['worktree', 'patch', 'test', 'review'], 'resource_scope': 'workspace', 'approval_mode': 'auto_safe'},
            {'tool_id': 'axx.computer', 'operation_kinds': ['files'], 'resource_scope': 'workspace', 'approval_mode': 'auto_safe'},
        ],
    },
    'PRISM': {
        'runtime': 'none',
        'foreground_policy': 'deny',
        'memory_scope': 'project',
        'delegation_enabled': False,
        'max_delegate_depth': 0,
        'max_cost_usd': 0.50,
        'quality_criteria': 'Unidades métricas explícitas, congruencia STEP/GLB y geometría sin colisiones.',
        'tool_grants': [
            {'tool_id': 'axx.spatial', 'operation_kinds': ['read', 'patch', 'qa', 'cad', 'export'], 'resource_scope': 'omega:*', 'approval_mode': 'auto_safe'},
            {'tool_id': 'axx.computer', 'operation_kinds': ['files'], 'resource_scope': 'workspace', 'approval_mode': 'auto_safe'},
        ],
    },
    'SCOUT': {
        'runtime': 'none',
        'foreground_policy': 'deny',
        'memory_scope': 'agent',
        'delegation_enabled': False,
        'max_delegate_depth': 0,
        'max_cost_usd': 0.40,
        'quality_criteria': 'Separación estricta entre fuentes observadas y supuestos sintéticos de prueba.',
        'tool_grants': [
            {'tool_id': 'axx.commands', 'operation_kinds': ['read', 'search'], 'resource_scope': 'omega:*', 'approval_mode': 'auto_safe'},
            {'tool_id': 'axx.computer', 'operation_kinds': ['files'], 'resource_scope': 'workspace', 'approval_mode': 'auto_safe'},
        ],
    },
    'LEDGER': {
        'runtime': 'none',
        'foreground_policy': 'deny',
        'memory_scope': 'project',
        'delegation_enabled': False,
        'max_delegate_depth': 0,
        'max_cost_usd': 0.40,
        'quality_criteria': 'Cálculos deterministas reproducibles, moneda explícita y reconciliación de subtotales.',
        'tool_grants': [
            {'tool_id': 'axx.commands', 'operation_kinds': ['calculate', 'read'], 'resource_scope': 'omega:*', 'approval_mode': 'auto_safe'},
            {'tool_id': 'axx.computer', 'operation_kinds': ['files'], 'resource_scope': 'workspace', 'approval_mode': 'auto_safe'},
        ],
    },
    'CHRONOS': {
        'runtime': 'none',
        'foreground_policy': 'deny',
        'memory_scope': 'agent',
        'delegation_enabled': False,
        'max_delegate_depth': 0,
        'max_cost_usd': 0.25,
        'quality_criteria': 'Cronograma aislado en el workspace sin mutar calendarios personales.',
        'tool_grants': [
            {'tool_id': 'axx.computer', 'operation_kinds': ['files'], 'resource_scope': 'workspace', 'approval_mode': 'auto_safe'},
        ],
    },
    'SENTINEL': {
        'runtime': 'none',
        'foreground_policy': 'deny',
        'memory_scope': 'agent',
        'delegation_enabled': False,
        'max_delegate_depth': 0,
        'max_cost_usd': 0.50,
        'quality_criteria': 'Verificación independiente con salidas reproducibles, nunca autocomplaciente.',
        'tool_grants': [
            {'tool_id': 'axx.commands', 'operation_kinds': ['verify', 'audit'], 'resource_scope': 'omega:*', 'approval_mode': 'auto_safe'},
            {'tool_id': 'axx.code', 'operation_kinds': ['test', 'review'], 'resource_scope': 'workspace', 'approval_mode': 'auto_safe'},
            {'tool_id': 'axx.computer', 'operation_kinds': ['files'], 'resource_scope': 'workspace', 'approval_mode': 'auto_safe'},
        ],
    },
    'ARCHIVE': {
        'runtime': 'none',
        'foreground_policy': 'deny',
        'memory_scope': 'explicit_shared',
        'delegation_enabled': False,
        'max_delegate_depth': 0,
        'max_cost_usd': 0.30,
        'quality_criteria': 'Aislamiento estricto de memoria privada y trazabilidad de habilidades promovidas.',
        'tool_grants': [
            {'tool_id': 'axx.commands', 'operation_kinds': ['memory', 'archive'], 'resource_scope': 'omega:*', 'approval_mode': 'auto_safe'},
            {'tool_id': 'axx.computer', 'operation_kinds': ['files'], 'resource_scope': 'workspace', 'approval_mode': 'auto_safe'},
        ],
    },
    'OPERATOR': {
        'runtime': 'host_foreground',
        'foreground_policy': 'ask',
        'memory_scope': 'agent',
        'delegation_enabled': False,
        'max_delegate_depth': 0,
        'max_cost_usd': 0.50,
        'quality_criteria': 'Prioridad absoluta a REFLEX y UIA con abstención ante ambigüedad o ventana obsoleta.',
        'tool_grants': [
            {'tool_id': 'axx.commands', 'operation_kinds': ['reflex', 'uia'], 'resource_scope': 'omega:*', 'approval_mode': 'ask'},
            {'tool_id': 'axx.computer', 'operation_kinds': ['files', 'uia', 'foreground'], 'resource_scope': 'workspace', 'approval_mode': 'ask'},
            {'tool_id': 'axx.spatial', 'operation_kinds': ['read', 'qa'], 'resource_scope': 'omega:*', 'approval_mode': 'auto_safe'},
        ],
    },
    'PULSE': {
        'runtime': 'none',
        'foreground_policy': 'deny',
        'memory_scope': 'agent',
        'delegation_enabled': False,
        'max_delegate_depth': 0,
        'max_cost_usd': 0.25,
        'quality_criteria': 'Lectura objetiva de CPU, RAM, GPU/VRAM y latencias reales sin extrapolar.',
        'tool_grants': [
            {'tool_id': 'axx.commands', 'operation_kinds': ['telemetry', 'benchmark'], 'resource_scope': 'omega:*', 'approval_mode': 'auto_safe'},
            {'tool_id': 'axx.computer', 'operation_kinds': ['files'], 'resource_scope': 'workspace', 'approval_mode': 'auto_safe'},
        ],
    },
    'MUSE': {
        'runtime': 'none',
        'foreground_policy': 'deny',
        'memory_scope': 'project',
        'delegation_enabled': False,
        'max_delegate_depth': 0,
        'max_cost_usd': 0.35,
        'quality_criteria': 'Presentación clara basada únicamente en artefactos y métricas verificadas.',
        'tool_grants': [
            {'tool_id': 'axx.computer', 'operation_kinds': ['files'], 'resource_scope': 'workspace', 'approval_mode': 'auto_safe'},
            {'tool_id': 'axx.spatial', 'operation_kinds': ['read'], 'resource_scope': 'omega:*', 'approval_mode': 'auto_safe'},
        ],
    },
    'FLOW': {
        'runtime': 'none',
        'foreground_policy': 'deny',
        'memory_scope': 'project',
        'delegation_enabled': True,
        'max_delegate_depth': 1,
        'max_cost_usd': 0.50,
        'quality_criteria': 'Rutinas tipadas con validación de permisos, simulación, idempotencia y recuperación.',
        'tool_grants': [
            {'tool_id': 'axx.commands', 'operation_kinds': ['routine', 'schedule'], 'resource_scope': 'omega:*', 'approval_mode': 'auto_safe'},
            {'tool_id': 'axx.computer', 'operation_kinds': ['files'], 'resource_scope': 'workspace', 'approval_mode': 'auto_safe'},
        ],
    },
}

TEAM_COLLABORATION_MODES = {
    'Genesis Engineering': 'pipeline',
    'Architectural Atelier': 'parallel',
    'Executive Office': 'sequential',
    'Deep Research Lab': 'pipeline',
    'Autonomous Operations': 'continuous_operations',
    'Creative Media Studio': 'parallel',
    'Business Intelligence': 'expert_review',
    'Digital Infrastructure': 'pipeline',
    'Life Project Command': 'hierarchical',
    'AXX Command Council': 'council',
}


def build_team_graph(title: str, names: list[str]) -> dict:
    """Build a valid acyclic Team DAG connecting lead -> workers -> reviewer (SENTINEL) -> ARCHIVE/FLOW."""
    nodes = []
    for idx, name in enumerate(names):
        col = idx % 4
        row = idx // 4
        nodes.append({
            'agent_id': 'syndicate-' + name.lower(),
            'x': round(80.0 + col * 240.0, 1),
            'y': round(80.0 + row * 160.0, 1),
            'instruction': f'{name}: ejecutar entregable verificado para {title}.',
        })
    edges = []
    seen_pairs: set[tuple[str, str]] = set()

    def add_edge(src_name: str, dst_name: str, label: str, transfer: str = 'summary') -> None:
        if src_name == dst_name or src_name not in names or dst_name not in names:
            return
        pair = (src_name, dst_name)
        if pair in seen_pairs:
            return
        seen_pairs.add(pair)
        edges.append({
            'from': 'syndicate-' + src_name.lower(),
            'to': 'syndicate-' + dst_name.lower(),
            'label': label,
            'transfer': transfer,
        })

    if not names:
        return {'nodes': nodes, 'edges': edges}
    lead = 'ATLAS' if 'ATLAS' in names and title == 'AXX Command Council' else names[0]
    reviewer = 'SENTINEL' if 'SENTINEL' in names and 'SENTINEL' != lead else None
    finalizers = [n for n in ('ARCHIVE', 'FLOW') if n in names and n != lead and n != reviewer]
    workers = [n for n in names if n != lead and n != reviewer and n not in finalizers]

    mode = TEAM_COLLABORATION_MODES.get(title, 'parallel')
    if mode in ('sequential', 'pipeline') and len(workers) > 1:
        prev = lead
        for w in workers:
            add_edge(prev, w, 'handoff')
            prev = w
        if reviewer:
            add_edge(prev, reviewer, 'verify')
        tail_src = reviewer or prev
        for f in finalizers:
            add_edge(tail_src, f, 'consolidate', transfer='artifact_only')
    else:
        for w in workers:
            add_edge(lead, w, 'assign')
            if reviewer:
                add_edge(w, reviewer, 'verify')
            elif finalizers:
                add_edge(w, finalizers[0], 'consolidate', transfer='artifact_only')
        if not workers and reviewer:
            add_edge(lead, reviewer, 'verify')
        if reviewer:
            for f in finalizers:
                add_edge(reviewer, f, 'publish_skill', transfer='artifact_only')
        elif not workers:
            for f in finalizers:
                add_edge(lead, f, 'consolidate', transfer='artifact_only')
    return {'nodes': nodes, 'edges': edges}
