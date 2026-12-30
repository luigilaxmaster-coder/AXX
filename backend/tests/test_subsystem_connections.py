"""Exercise declared assembly constraints through subsystem composition."""
import copy
import unittest

from backend.presentation_plan import PlanError
from backend.spatial.assembly_generation import compose_assembly, validate_design, validate_subsystem


def design():
    return validate_design({
        'title': 'Ensamblaje de referencia', 'summary': 'Dos grupos con conexiones declaradas.',
        'subsystems': [
            {'key': 'a1', 'name': 'Circuito', 'purpose': 'Enlazar dos puertos.',
             'material_notes': 'Cuerpo cerámico mate; contactos de cobre satinado.',
             'components': ['Puertos'], 'position': [0, 0, 0], 'size': [4, 2, 2]},
            {'key': 'a2', 'name': 'Soporte', 'purpose': 'Sostener el conjunto.',
             'components': ['Soporte'], 'position': [0, 0, 0], 'size': [1, 1, 1]},
        ],
        'steps': [{'id': f's{i}', 'title': f'Paso {i}', 'body': 'Representación conceptual.',
                   'narration': 'Funcionamiento ilustrativo.', 'basis': 'assumed', 'focus_groups': ['a1']}
                  for i in range(1, 5)],
    })


def box(oid, position):
    return {'id': oid, 'label': 'Puerto', 'shape': 'box', 'size': [.5, .5, .5],
            'position': position, 'color': '#8196a2'}


def circuit():
    return {
        'objects': [box('o1', [0, 0, 0]), box('o2', [2, 0, 0]),
                    {'id': 'o3', 'label': 'Conducto', 'shape': 'procedural',
                     'size': [2, .1, .1], 'position': [0, 0, 0], 'color': '#8196a2',
                     'geometry': {'op': 'sweep', 'path': [[0, 0, 0], [2, 0, 0]], 'radius': .03}}],
        'component_bindings': {'Puertos': ['o1', 'o2', 'o3']},
        'constraints': [{'id': 'a1-c1', 'kind': 'attach', 'object_id': 'o2', 'target_id': 'o1',
                         'offset': [2, 0, 0]}],
        'connections': [{'id': 'a1-wire', 'object_id': 'o3', 'kind': 'tube',
                         'from': {'object_id': 'o1', 'anchor': [0, 0, 0], 'connector_type': 'water'},
                         'to': {'object_id': 'o2', 'anchor': [0, 0, 0], 'connector_type': 'water'},
                         'radius': .03}],
    }


class SubsystemConnectionsTests(unittest.TestCase):
    def setUp(self):
        self.design = design()

    def test_after_the_last_repair_only_the_connection_without_its_part_is_left_out(self):
        from backend.presentation_plan import keep_what_was_built
        check = lambda raw: validate_subsystem(raw, self.design, self.design['subsystems'][0], 0, 24, require_bindings=True)
        raw = circuit()
        wire = raw['connections'][0]
        raw['connections'] = [{**wire, 'id': 'no-pipe', 'object_id': 'o9'},
                              {**wire, 'id': 'no-end', 'to': {**wire['to'], 'object_id': 'o8'}}, wire]
        before = copy.deepcopy(raw)
        with self.assertRaises(PlanError):
            check(raw)
        scene, kept, notes = keep_what_was_built(raw, check)
        self.assertEqual(raw, before)
        self.assertEqual([c['id'] for c in scene['connections']], ['a1-wire'])
        self.assertEqual([c['id'] for c in kept['connections']], ['a1-wire'])
        self.assertEqual((len(notes), 'o9' in notes[0], 'o8' in notes[1]), (2, True, True))
        raw['connections'] = raw['connections'][:1]
        self.assertNotIn('connections', keep_what_was_built(raw, check)[1])
        raw['objects'][0]['size'] = 'grande'  # any other defect still rejects the drawing
        with self.assertRaises(PlanError):
            keep_what_was_built(raw, check)

    def test_constraints_and_connections_survive_composition(self):
        self.assertEqual(self.design['subsystems'][0]['material_notes'],
                         'Cuerpo cerámico mate; contactos de cobre satinado.')
        raw = circuit()
        first = validate_subsystem(raw, self.design, self.design['subsystems'][0], 0, 24, require_bindings=True)
        second = validate_subsystem({'objects': [box('o101', [0, -1, 0])],
                                     'component_bindings': {'Soporte': ['o101']}},
                                    self.design, self.design['subsystems'][1], 1, 24, require_bindings=True)
        plan = compose_assembly(self.design, [first, second])
        self.assertEqual(plan['scene']['constraints'][0]['id'], 'a1-c1')
        self.assertEqual(plan['scene']['connections'][0]['id'], 'a1-wire')
        wire = next(o for o in plan['scene']['objects'] if o['id'] == 'o3')
        self.assertEqual(wire['geometry']['path'][0], [0, 0, 0])
        self.assertEqual(wire['geometry']['path'][-1], [2, 0, 0])
        self.assertNotIn('engineering_verified', plan['scene'])
        self.assertEqual(raw, circuit(), 'Validation must not mutate the original source.')

    def test_legacy_design_defaults_material_guidance_and_rejects_unbounded_notes(self):
        source = {
            'title': 'Legacy', 'summary': 'Diseño previo',
            'subsystems': [{'key': 'a1', 'name': 'A', 'purpose': 'Pieza A', 'components': ['A'],
                            'position': [0, 0, 0], 'size': [1, 1, 1]},
                           {'key': 'a2', 'name': 'B', 'purpose': 'Pieza B', 'components': ['B'],
                            'position': [0, 0, 0], 'size': [1, 1, 1]}],
            'steps': [{'id': f's{i}', 'title': f'Paso {i}', 'body': 'Conceptual.',
                       'narration': 'Conceptual.', 'basis': 'assumed'} for i in range(1, 5)],
        }
        legacy = validate_design(source)
        self.assertEqual([s['material_notes'] for s in legacy['subsystems']], [None, None])
        source['subsystems'][0]['material_notes'] = 'x' * 401
        with self.assertRaises(PlanError):
            validate_design(source)

    def test_a_later_subsystem_can_connect_to_parts_already_built(self):
        first = validate_subsystem(circuit(), self.design, self.design['subsystems'][0], 0, 24, require_bindings=True)
        pipe = {**circuit()['objects'][2], 'id': 'o102'}
        raw = {'objects': [box('o101', [0, -1, 0]), pipe], 'component_bindings': {'Soporte': ['o101', 'o102']},
               'connections': [{'id': 'a2-pipe', 'object_id': 'o102', 'kind': 'tube', 'radius': .03,
                                'from': {'object_id': 'o1', 'anchor': [0, 0, 0]},
                                'to': {'object_id': 'o101', 'anchor': [0, 0, 0]}}]}
        args = (self.design, self.design['subsystems'][1], 1, 24)
        with self.assertRaisesRegex(PlanError, 'a2-pipe → o1'):
            validate_subsystem(raw, *args, require_bindings=True)
        second = validate_subsystem(raw, *args, require_bindings=True, previous=first['objects'])
        self.assertEqual([o['id'] for o in second['objects']], ['o101', 'o102'])
        plan = compose_assembly(self.design, [first, second])
        self.assertEqual([c['id'] for c in plan['scene']['connections']], ['a1-wire', 'a2-pipe'])
        path = next(o for o in plan['scene']['objects'] if o['id'] == 'o102')['geometry']['path']
        self.assertEqual((path[0], path[-1]), ([0, 0, 0], [0, -1, 0]))
        raw['connections'][0]['object_id'] = 'o3'  # another stage's part cannot be rerouted
        with self.assertRaisesRegex(PlanError, 'subsistema actual'):
            validate_subsystem(raw, *args, require_bindings=True, previous=first['objects'])

    def test_a_straight_pipe_with_in_and_out_connectors_is_routed(self):
        # Real Gemma answers: the pipe comes as an extrusion and the ends as fluid_out / fluid_in.
        first = validate_subsystem(circuit(), self.design, self.design['subsystems'][0], 0, 24, require_bindings=True)
        pipe = {**circuit()['objects'][2], 'id': 'o102', 'geometry': {
            'op': 'extrude', 'profile': [[-.1, -.1], [.1, -.1], [.1, .1], [-.1, .1]], 'depth': 1}}
        link = {'id': 'a2-pipe', 'object_id': 'o102', 'kind': 'tube', 'radius': .03,
                'from': {'object_id': 'o1', 'anchor': [0, 0, 0], 'connector_type': 'fluid_out'},
                'to': {'object_id': 'o101', 'anchor': [0, 0, 0], 'connector_type': 'fluid_in'}}
        raw = {'objects': [box('o101', [0, -1, 0]), pipe], 'component_bindings': {'Soporte': ['o101', 'o102']},
               'connections': [link]}
        def build():
            return validate_subsystem(raw, self.design, self.design['subsystems'][1], 1, 24, require_bindings=True,
                                      previous=first['objects'])
        self.assertEqual(build()['objects'][1]['geometry']['op'], 'sweep')
        link['from']['connector_type'], link['to']['connector_type'] = 'discharge', 'inlet'
        build()
        link['from']['connector_type'], link['to']['connector_type'] = 'fluid_out', 'power'
        with self.assertRaisesRegex(PlanError, 'fluid y power'):
            build()
        link['to'].update(connector_type='fluid_in', anchor=[0, 1, 0])  # same global point as o1
        with self.assertRaisesRegex(PlanError, 'mismo punto global'):
            build()
        link['to'].update(object_id='o102', anchor=[1.2, 0, 0])  # the pipe's far end is free
        self.assertEqual(len(build()['connections']), 1)
        link['from'].update(object_id='o102')
        with self.assertRaisesRegex(PlanError, 'al menos una pieza distinta'):
            build()

    def test_model_named_ids_are_mapped_with_their_references(self):
        from backend.spatial.assembly_generation import normalize_subsystem_ids
        raw = copy.deepcopy(self.design)
        for system, key in zip(raw['subsystems'], ('tank', 'pump')):
            system['key'] = key
        for number, step in enumerate(raw['steps']):
            step.update(id=f'paso {number}', focus_groups=['pump'])
        fixed = validate_design(raw)
        self.assertEqual([s['key'] for s in fixed['subsystems']], ['a1', 'a2'])
        self.assertEqual((fixed['steps'][0]['id'], fixed['steps'][0]['focus_groups']), ('s1', ['a2']))
        stage = {'objects': [box('o101', [0, 0, 0]), box('pipe_main', [0, 1, 0])],
                 'component_bindings': {'pipe_main': ['pipe_main']},
                 'connections': [{'object_id': 'pipe_main', 'from': {'object_id': 'o1'}, 'to': {'object_id': 'o101'}}]}
        mapped = normalize_subsystem_ids(stage, 1, [{'id': 'o1'}])
        self.assertEqual(mapped['component_bindings'], {'pipe_main': ['o110']})
        self.assertEqual((mapped['connections'][0]['object_id'], mapped['connections'][0]['from']['object_id']), ('o110', 'o1'))
        shifted = normalize_subsystem_ids({'objects': [box(f'o2{n:02}', [0, n, 0]) for n in range(1, 13)]}, 1)
        self.assertEqual([o['id'] for o in shifted['objects']], [f'o1{n:02}' for n in range(1, 13)])
        # A name that already belongs to an earlier stage is ambiguous, so it is left for the validator to reject.
        stage['objects'][1]['id'] = 'o1'
        self.assertIs(normalize_subsystem_ids(stage, 1, [{'id': 'o1'}]), stage)

    def test_zero_taper_means_a_tube_that_keeps_its_radius(self):
        from backend.spatial.geometric_skill_registry import _parameters
        params = {'path': [[0, 0, 0], [1, 0, 0]], 'radius': .08, 'wall': .02, 'taper': 0}
        self.assertEqual(_parameters('hollow_conduit', params)['taper'], 1)

    def test_unknown_endpoints_and_repeated_ids_fail(self):
        bad = circuit()
        bad['connections'][0]['to']['object_id'] = 'o101'
        with self.assertRaises(PlanError):
            validate_subsystem(bad, self.design, self.design['subsystems'][0], 0, 24, require_bindings=True)
        first = validate_subsystem(circuit(), self.design, self.design['subsystems'][0], 0, 24, require_bindings=True)
        second = copy.deepcopy(first)
        with self.assertRaisesRegex(PlanError, 'duplicado'):
            compose_assembly(self.design, [first, second])
        with self.assertRaisesRegex(PlanError, 'exactamente'):
            compose_assembly(self.design, [first])


if __name__ == '__main__':
    unittest.main()
