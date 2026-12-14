"""AXX Magic Pen Scientific Solvers (D-002 / D-007).

Enforces strict separation between:
- `'kinematic_ideal'` -> geometric rigid-body linkage motion (`unverified_kinematics_only`)
- `'educational_approximation'` -> simplified conceptual estimates (`educational_approximation_only`)
- `'fem_static_linear'` -> real 2D structural truss FEM solver (`scipy.linalg.solve` + `numpy`)
- `'cfd_incompressible_2d'` -> real 2D incompressible Navier-Stokes projection & Pressure-Poisson solver (`scipy.ndimage` + `numpy`)

Never presents ideal kinematics or educational approximations as verified FEM/CFD engineering results.
"""
from __future__ import annotations

import math
from typing import Any, Sequence


SIMULATION_DISCIPLINES: dict[str, dict[str, Any]] = {
    'kinematic_ideal': {
        'verification_level': 'unverified_kinematics_only',
        'is_engineering_verified': False,
        'description': 'Ideal rigid-body kinematic linkage solver (geometric motion only).',
        'default_disclaimer': (
            'unverified_kinematics_only: Ideal rigid-body geometry motion only. '
            'Does NOT evaluate stress, strain, deflection, fluid forces, or structural safety.'
        ),
    },
    'educational_approximation': {
        'verification_level': 'educational_approximation_only',
        'is_engineering_verified': False,
        'description': 'Simplified analytical/educational formula for conceptual intuition only.',
        'default_disclaimer': (
            'educational_approximation_only: Conceptual textbook approximation; '
            'NOT a verified FEM/CFD engineering simulation.'
        ),
    },
    'fem_static_linear': {
        'verification_level': 'verified_numerical_fem',
        'is_engineering_verified': True,
        'description': '2D linear static finite-element truss solver using global stiffness assembly.',
        'default_disclaimer': (
            'Linear-elastic, small-displacement, pin-jointed 2D truss idealization. '
            'Excludes buckling, nonlinear plasticity, and 3D out-of-plane effects.'
        ),
    },
    'cfd_incompressible_2d': {
        'verification_level': 'verified_numerical_cfd',
        'is_engineering_verified': True,
        'description': '2D laminar incompressible Navier-Stokes projection and Pressure-Poisson solver.',
        'default_disclaimer': (
            '2D laminar incompressible Newtonian flow on a bounded Cartesian grid. '
            'Excludes 3D effects, turbulence modeling, and thermal compressibility.'
        ),
    },
}

REQUIRED_OUTPUT_FIELDS = frozenset({
    'discipline',
    'verification_level',
    'is_engineering_verified',
    'solver_backend',
    'assumptions',
    'convergence',
    'engineering_disclaimer',
})


class ScientificSolverError(ValueError):
    """Base error for scientific solver input, convergence, or contract violations."""


class SolverSingularityError(ScientificSolverError):
    """Raised when a structural system is statically unstable or singular."""


class SimulationContractError(ScientificSolverError):
    """Raised when a simulation output violates modality or verification-level truthfulness."""


def validate_simulation_output(
    result: dict[str, Any],
    *,
    claimed_discipline: str | None = None,
    require_engineering_verified: bool = False,
) -> dict[str, Any]:
    """Verify simulation contract fields and block misrepresenting kinematics/approximations as FEM/CFD."""
    if not isinstance(result, dict):
        raise SimulationContractError('Simulation output must be a dictionary')
    missing = sorted(REQUIRED_OUTPUT_FIELDS - set(result.keys()))
    if missing:
        raise SimulationContractError(f'Simulation output missing contract fields: {missing}')

    discipline = result.get('discipline')
    if discipline not in SIMULATION_DISCIPLINES:
        raise SimulationContractError(f'Unknown simulation discipline: {discipline!r}')

    spec = SIMULATION_DISCIPLINES[discipline]
    is_verified = bool(result.get('is_engineering_verified'))
    if not spec['is_engineering_verified'] and is_verified:
        raise SimulationContractError(
            f'Discipline {discipline!r} cannot claim is_engineering_verified=True'
        )

    if discipline == 'kinematic_ideal' and result.get('verification_level') != 'unverified_kinematics_only':
        raise SimulationContractError(
            "kinematic_ideal must carry verification_level='unverified_kinematics_only'"
        )
    if discipline == 'educational_approximation' and result.get('verification_level') != 'educational_approximation_only':
        raise SimulationContractError(
            "educational_approximation must carry verification_level='educational_approximation_only'"
        )

    if claimed_discipline is not None:
        if claimed_discipline not in SIMULATION_DISCIPLINES:
            raise SimulationContractError(f'Unknown claimed_discipline: {claimed_discipline!r}')
        if claimed_discipline != discipline:
            raise SimulationContractError(
                f'Misrepresentation blocked: output from {discipline!r} cannot be presented as {claimed_discipline!r}'
            )

    if require_engineering_verified:
        conv = result.get('convergence') or {}
        if not is_verified or not conv.get('converged'):
            raise SimulationContractError(
                f'Engineering verification required, but {discipline!r} is unverified or unconverged'
            )

    return {'valid': True, 'discipline': discipline, 'verification_level': result['verification_level']}


def _normalize_supports(
    num_nodes: int,
    supports: dict[int, Any] | Sequence[tuple[int, bool, bool]],
) -> list[bool]:
    fixed = [False] * (2 * num_nodes)
    if isinstance(supports, dict):
        items = supports.items()
    else:
        items = [(row[0], (row[1], row[2])) for row in supports]

    for raw_idx, spec in items:
        idx = int(raw_idx)
        if not (0 <= idx < num_nodes):
            raise ScientificSolverError(f'Support node index {idx} out of range [0, {num_nodes - 1}]')
        if isinstance(spec, str):
            s = spec.strip().lower()
            if s in ('pin', 'pinned', 'fixed', 'clamp', 'encastre'):
                fx, fy = True, True
            elif s in ('roller_x', 'roller_horizontal', 'slide_x'):
                fx, fy = False, True
            elif s in ('roller_y', 'roller_vertical', 'slide_y'):
                fx, fy = True, False
            else:
                raise ScientificSolverError(f'Unknown support preset {spec!r}')
        elif isinstance(spec, (tuple, list)) and len(spec) == 2:
            fx, fy = bool(spec[0]), bool(spec[1])
        else:
            raise ScientificSolverError(f'Invalid support specification for node {idx}: {spec!r}')
        if fx:
            fixed[2 * idx] = True
        if fy:
            fixed[2 * idx + 1] = True
    return fixed


def solve_fem_truss_2d(
    *,
    nodes: Sequence[Sequence[float]],
    elements: Sequence[dict[str, Any] | Sequence[Any]],
    loads: dict[int, Sequence[float]] | Sequence[dict[str, Any]],
    supports: dict[int, Any] | Sequence[tuple[int, bool, bool]],
    default_yield_strength_pa: float = 250.0e6,
    residual_tol: float = 1.0e-8,
) -> dict[str, Any]:
    """Solve a 2D linear static pin-jointed truss via global stiffness assembly and `scipy.linalg.solve`."""
    if not isinstance(nodes, (list, tuple)) or len(nodes) < 2:
        raise ScientificSolverError('nodes must contain at least 2 (x, y) coordinates')
    if not isinstance(elements, (list, tuple)) or len(elements) < 1:
        raise ScientificSolverError('elements must contain at least 1 bar member')
    if default_yield_strength_pa <= 0 or not math.isfinite(default_yield_strength_pa):
        raise ScientificSolverError('default_yield_strength_pa must be positive and finite')

    import numpy as np
    from scipy import linalg as scipy_linalg

    coords = np.asarray(nodes, dtype=np.float64)
    if coords.ndim != 2 or coords.shape[1] != 2 or not np.all(np.isfinite(coords)):
        raise ScientificSolverError('nodes must have shape (N, 2) with finite coordinates in meters')
    n_nodes = coords.shape[0]
    n_dof = 2 * n_nodes

    K = np.zeros((n_dof, n_dof), dtype=np.float64)
    parsed_elements: list[dict[str, Any]] = []

    for e_idx, elem in enumerate(elements):
        if isinstance(elem, dict):
            n1 = int(elem['n1'])
            n2 = int(elem['n2'])
            area = float(elem['area_m2'])
            young = float(elem['E_pa'])
            yield_pa = float(elem.get('yield_strength_pa', default_yield_strength_pa))
            label = str(elem.get('label') or f'member_{e_idx}')
        elif isinstance(elem, (list, tuple)) and len(elem) >= 4:
            n1, n2 = int(elem[0]), int(elem[1])
            area = float(elem[2])
            young = float(elem[3])
            yield_pa = float(elem[4]) if len(elem) >= 5 else float(default_yield_strength_pa)
            label = f'member_{e_idx}'
        else:
            raise ScientificSolverError(f'Invalid element specification at index {e_idx}')

        if not (0 <= n1 < n_nodes and 0 <= n2 < n_nodes) or n1 == n2:
            raise ScientificSolverError(f'Invalid node indices ({n1}, {n2}) on element {e_idx}')
        if area <= 0 or young <= 0 or yield_pa <= 0 or not all(math.isfinite(v) for v in (area, young, yield_pa)):
            raise ScientificSolverError(f'Element {e_idx} requires positive finite area_m2, E_pa, and yield_strength_pa')

        dx = float(coords[n2, 0] - coords[n1, 0])
        dy = float(coords[n2, 1] - coords[n1, 1])
        length = math.hypot(dx, dy)
        if length <= 1e-12:
            raise ScientificSolverError(f'Zero-length element {e_idx} between nodes {n1} and {n2}')
        c = dx / length
        s = dy / length
        ke = (young * area / length) * np.array(
            [
                [c * c, c * s, -c * c, -c * s],
                [c * s, s * s, -c * s, -s * s],
                [-c * c, -c * s, c * c, c * s],
                [-c * s, -s * s, c * s, s * s],
            ],
            dtype=np.float64,
        )
        dofs = [2 * n1, 2 * n1 + 1, 2 * n2, 2 * n2 + 1]
        K[np.ix_(dofs, dofs)] += ke
        parsed_elements.append({
            'index': e_idx,
            'label': label,
            'n1': n1,
            'n2': n2,
            'area_m2': area,
            'E_pa': young,
            'yield_strength_pa': yield_pa,
            'length_m': length,
            'cos': c,
            'sin': s,
            'dofs': dofs,
        })

    F = np.zeros(n_dof, dtype=np.float64)
    if isinstance(loads, dict):
        load_items = [(int(k), float(v[0]), float(v[1])) for k, v in loads.items()]
    else:
        load_items = [(int(row['node']), float(row.get('fx', 0.0)), float(row.get('fy', 0.0))) for row in loads]
    for node_idx, fx, fy in load_items:
        if not (0 <= node_idx < n_nodes):
            raise ScientificSolverError(f'Load node index {node_idx} out of range')
        if not (math.isfinite(fx) and math.isfinite(fy)):
            raise ScientificSolverError(f'Non-finite load on node {node_idx}')
        F[2 * node_idx] += fx
        F[2 * node_idx + 1] += fy

    fixed_mask = np.asarray(_normalize_supports(n_nodes, supports), dtype=bool)
    free_dofs = np.flatnonzero(~fixed_mask)
    fixed_dofs = np.flatnonzero(fixed_mask)
    if len(free_dofs) == 0:
        raise SolverSingularityError('All degrees of freedom are constrained; at least one free DOF is required')
    if len(fixed_dofs) < 3:
        raise SolverSingularityError('2D truss requires at least 3 constrained DOFs to prevent rigid-body motion')

    K_ff = K[np.ix_(free_dofs, free_dofs)]
    F_f = F[free_dofs]

    cond = float(np.linalg.cond(K_ff))
    if not math.isfinite(cond) or cond > 1.0e14:
        raise SolverSingularityError(
            f'Truss stiffness matrix is singular or statically unstable (cond={cond:.3e})'
        )

    try:
        u_f = scipy_linalg.solve(K_ff, F_f, assume_a='sym')
    except Exception as exc:  # pragma: no cover - fallback for near-singular cases
        raise SolverSingularityError(f'scipy.linalg.solve failed: {exc}') from exc

    u = np.zeros(n_dof, dtype=np.float64)
    u[free_dofs] = u_f

    nodal_internal = K @ u
    free_residual_vec = nodal_internal[free_dofs] - F_f
    residual_norm = float(np.linalg.norm(free_residual_vec))
    rel_residual = float(residual_norm / max(float(np.linalg.norm(F_f)), 1.0))

    # Reactions at constrained DOFs: R = K u - F
    reaction_vec = nodal_internal - F
    reaction_forces: dict[int, list[float]] = {}
    for dof in fixed_dofs:
        n_idx = int(dof // 2)
        if n_idx not in reaction_forces:
            reaction_forces[n_idx] = [0.0, 0.0]
        reaction_forces[n_idx][int(dof % 2)] = float(reaction_vec[dof])

    # Global residual with reaction forces included: ||K u - (F + R_support)|| == ||free_residual||
    support_reaction_full = np.zeros(n_dof, dtype=np.float64)
    support_reaction_full[fixed_dofs] = reaction_vec[fixed_dofs]
    global_residual_norm = float(np.linalg.norm(nodal_internal - (F + support_reaction_full)))

    element_results: list[dict[str, Any]] = []
    max_abs_stress = 0.0
    min_safety_factor = math.inf

    for elem in parsed_elements:
        u_e = u[elem['dofs']]
        c, s, L = elem['cos'], elem['sin'], elem['length_m']
        axial_elongation = float((-c * u_e[0]) + (-s * u_e[1]) + (c * u_e[2]) + (s * u_e[3]))
        strain = axial_elongation / L
        stress = elem['E_pa'] * strain
        axial_force = elem['area_m2'] * stress
        abs_stress = abs(stress)
        max_abs_stress = max(max_abs_stress, abs_stress)
        sf = (elem['yield_strength_pa'] / abs_stress) if abs_stress > 1e-12 else math.inf
        min_safety_factor = min(min_safety_factor, sf)
        element_results.append({
            'index': elem['index'],
            'label': elem['label'],
            'n1': elem['n1'],
            'n2': elem['n2'],
            'length_m': L,
            'strain': strain,
            'axial_force_n': axial_force,
            'axial_stress_pa': stress,
            'yield_strength_pa': elem['yield_strength_pa'],
            'safety_factor': sf,
        })

    converged = bool(
        math.isfinite(residual_norm)
        and math.isfinite(global_residual_norm)
        and residual_norm <= float(residual_tol)
    )
    displacements = [[float(u[2 * i]), float(u[2 * i + 1])] for i in range(n_nodes)]
    max_disp = float(max(math.hypot(dx_u, dy_u) for dx_u, dy_u in displacements))

    return {
        'discipline': 'fem_static_linear',
        'verification_level': 'verified_numerical_fem' if converged else 'unconverged_numerical_fem',
        'is_engineering_verified': converged,
        'solver_backend': 'scipy.linalg.solve+numpy',
        'assumptions': [
            'Linear-elastic isotropic Hookean material response',
            'Small displacements and small strains (undeformed geometry stiffness)',
            'Frictionless pin-jointed 2D truss members carrying axial loads only',
            'No Euler buckling, plastic yielding, or dynamic inertia included',
        ],
        'convergence': {
            'converged': converged,
            'residual_norm': residual_norm,
            'relative_residual': rel_residual,
            'global_equilibrium_residual': global_residual_norm,
            'residual_tol': float(residual_tol),
            'condition_number': cond,
        },
        'displacements_m': displacements,
        'max_displacement_m': max_disp,
        'element_results': element_results,
        'reaction_forces_n': reaction_forces,
        'residual_norm': residual_norm,
        'max_stress_pa': max_abs_stress,
        'min_safety_factor': min_safety_factor,
        'engineering_disclaimer': SIMULATION_DISCIPLINES['fem_static_linear']['default_disclaimer'],
    }


def solve_cfd_channel_2d(
    *,
    nx: int = 41,
    ny: int = 21,
    length_m: float = 1.0,
    height_m: float = 0.2,
    inlet_velocity_ms: float = 0.1,
    density_kg_m3: float = 1.2,
    kinematic_viscosity_m2_s: float = 1.0e-3,
    mode: str = 'channel',
    tol: float = 1.0e-5,
    max_iters: int = 1200,
    poisson_iters: int = 80,
) -> dict[str, Any]:
    """Solve 2D incompressible Navier-Stokes channel or lid-driven cavity flow via Chorin projection.

    Uses `scipy.ndimage` stencils and `numpy` on a bounded staggered/collocated Cartesian grid.
    """
    mode_clean = str(mode or 'channel').strip().lower()
    if mode_clean not in ('channel', 'cavity'):
        raise ScientificSolverError(f'Unsupported CFD mode {mode!r}; expected channel or cavity')
    if not (12 <= int(nx) <= 128 and 12 <= int(ny) <= 128):
        raise ScientificSolverError('Grid dimensions nx, ny must be bounded within [12, 128]')
    if length_m <= 0 or height_m <= 0 or density_kg_m3 <= 0 or kinematic_viscosity_m2_s <= 0 or inlet_velocity_ms <= 0:
        raise ScientificSolverError('Physical fluid and geometry parameters must be positive')
    if not all(math.isfinite(v) for v in (length_m, height_m, density_kg_m3, kinematic_viscosity_m2_s, inlet_velocity_ms, tol)):
        raise ScientificSolverError('CFD input parameters must be finite')

    nx_i, ny_i = int(nx), int(ny)
    dx = float(length_m) / float(nx_i - 1)
    dy = float(height_m) / float(ny_i - 1)
    rho = float(density_kg_m3)
    nu = float(kinematic_viscosity_m2_s)
    u0 = float(inlet_velocity_ms)

    reynolds = (u0 * float(height_m)) / nu
    if reynolds > 2000.0:
        raise ScientificSolverError(
            f'Laminar 2D solver bounded to Re <= 2000 (computed Re={reynolds:.1f}); turbulence model required'
        )

    # Stable convective + viscous time step.
    dt_conv = 0.35 * min(dx, dy) / max(u0, 1e-12)
    dt_visc = 0.20 * (min(dx, dy) ** 2) / nu
    dt = min(dt_conv, dt_visc)

    import numpy as np
    from scipy import ndimage as scipy_ndimage

    u = np.zeros((ny_i, nx_i), dtype=np.float64)
    v = np.zeros((ny_i, nx_i), dtype=np.float64)
    p = np.zeros((ny_i, nx_i), dtype=np.float64)

    # Anisotropic 5-point Laplacian kernel for scipy.ndimage residual evaluation
    ax = 1.0 / (dx * dx)
    ay = 1.0 / (dy * dy)
    denom = 2.0 * (ax + ay)
    lap_kernel = np.array([[0.0, ay, 0.0], [ax, -denom, ax], [0.0, ay, 0.0]], dtype=np.float64)

    def apply_velocity_bcs(u_arr: np.ndarray, v_arr: np.ndarray) -> None:
        if mode_clean == 'channel':
            # Parabolic Poiseuille-compatible inlet profile with mean U0 (peak 1.5*U0) or uniform plug
            y_norm = np.linspace(0.0, 1.0, ny_i)
            u_inlet = 6.0 * u0 * y_norm * (1.0 - y_norm)
            u_arr[:, 0] = u_inlet
            v_arr[:, 0] = 0.0
            # Zero-gradient outlet
            u_arr[:, -1] = u_arr[:, -2]
            v_arr[:, -1] = v_arr[:, -2]
            # No-slip top & bottom walls
            u_arr[0, :] = 0.0
            u_arr[-1, :] = 0.0
            v_arr[0, :] = 0.0
            v_arr[-1, :] = 0.0
        else:
            # Lid-driven cavity
            u_arr[0, :] = 0.0
            v_arr[0, :] = 0.0
            u_arr[:, 0] = 0.0
            v_arr[:, 0] = 0.0
            u_arr[:, -1] = 0.0
            v_arr[:, -1] = 0.0
            u_arr[-1, :] = u0
            v_arr[-1, :] = 0.0

    def apply_pressure_bcs(p_arr: np.ndarray) -> None:
        p_arr[0, :] = p_arr[1, :]
        p_arr[-1, :] = p_arr[-2, :]
        p_arr[:, 0] = p_arr[:, 1]
        if mode_clean == 'channel':
            p_arr[:, -1] = 0.0
        else:
            p_arr[:, -1] = p_arr[:, -2]
            p_arr[0, 0] = 0.0

    # Initialize channel interior close to plug flow to speed steady convergence cleanly
    if mode_clean == 'channel':
        y_norm = np.linspace(0.0, 1.0, ny_i)[:, None]
        u[:, :] = 6.0 * u0 * y_norm * (1.0 - y_norm) * 0.5
    apply_velocity_bcs(u, v)

    # Prebuild red-black masks for vectorized SOR Poisson solver
    jj, ii = np.meshgrid(np.arange(1, nx_i - 1), np.arange(1, ny_i - 1))
    red_mask = ((ii + jj) % 2) == 0
    black_mask = ~red_mask
    omega = 1.65

    residual_l2 = math.inf
    div_l2 = math.inf
    poisson_res_l2 = math.inf
    converged = False
    iters_done = 0
    min_warmup = 40

    for it in range(1, int(max_iters) + 1):
        iters_done = it
        u_prev = u.copy()
        v_prev = v.copy()

        # First-order upwind advection + central viscous diffusion on interior
        du_dx_back = (u[1:-1, 1:-1] - u[1:-1, :-2]) / dx
        du_dx_fwd = (u[1:-1, 2:] - u[1:-1, 1:-1]) / dx
        du_dy_back = (u[1:-1, 1:-1] - u[:-2, 1:-1]) / dy
        du_dy_fwd = (u[2:, 1:-1] - u[1:-1, 1:-1]) / dy

        dv_dx_back = (v[1:-1, 1:-1] - v[1:-1, :-2]) / dx
        dv_dx_fwd = (v[1:-1, 2:] - v[1:-1, 1:-1]) / dx
        dv_dy_back = (v[1:-1, 1:-1] - v[:-2, 1:-1]) / dy
        dv_dy_fwd = (v[2:, 1:-1] - v[1:-1, 1:-1]) / dy

        u_int = u[1:-1, 1:-1]
        v_int = v[1:-1, 1:-1]

        adv_u = (
            np.where(u_int >= 0.0, u_int * du_dx_back, u_int * du_dx_fwd)
            + np.where(v_int >= 0.0, v_int * du_dy_back, v_int * du_dy_fwd)
        )
        adv_v = (
            np.where(u_int >= 0.0, u_int * dv_dx_back, u_int * dv_dx_fwd)
            + np.where(v_int >= 0.0, v_int * dv_dy_back, v_int * dv_dy_fwd)
        )

        # Viscous diffusion evaluated via scipy.ndimage.convolve stencil
        lap_u = scipy_ndimage.convolve(u, lap_kernel, mode='nearest')[1:-1, 1:-1]
        lap_v = scipy_ndimage.convolve(v, lap_kernel, mode='nearest')[1:-1, 1:-1]

        u_star = u.copy()
        v_star = v.copy()
        u_star[1:-1, 1:-1] = u_int + dt * (-adv_u + nu * lap_u)
        v_star[1:-1, 1:-1] = v_int + dt * (-adv_v + nu * lap_v)
        apply_velocity_bcs(u_star, v_star)

        div_star = np.zeros_like(p)
        div_star[1:-1, 1:-1] = (
            (u_star[1:-1, 2:] - u_star[1:-1, :-2]) / (2.0 * dx)
            + (v_star[2:, 1:-1] - v_star[:-2, 1:-1]) / (2.0 * dy)
        )
        rhs = (rho / dt) * div_star

        # Red-Black SOR for Pressure-Poisson: lap(p) = rhs
        rhs_int = rhs[1:-1, 1:-1]
        for _ in range(int(poisson_iters)):
            p_gs = (
                ax * (p[1:-1, 2:] + p[1:-1, :-2])
                + ay * (p[2:, 1:-1] + p[:-2, 1:-1])
                - rhs_int
            ) / denom
            p[1:-1, 1:-1][red_mask] = (1.0 - omega) * p[1:-1, 1:-1][red_mask] + omega * p_gs[red_mask]
            apply_pressure_bcs(p)
            p_gs2 = (
                ax * (p[1:-1, 2:] + p[1:-1, :-2])
                + ay * (p[2:, 1:-1] + p[:-2, 1:-1])
                - rhs_int
            ) / denom
            p[1:-1, 1:-1][black_mask] = (1.0 - omega) * p[1:-1, 1:-1][black_mask] + omega * p_gs2[black_mask]
            apply_pressure_bcs(p)

        # Correct velocities
        dp_dx = (p[1:-1, 2:] - p[1:-1, :-2]) / (2.0 * dx)
        dp_dy = (p[2:, 1:-1] - p[:-2, 1:-1]) / (2.0 * dy)
        u[1:-1, 1:-1] = u_star[1:-1, 1:-1] - (dt / rho) * dp_dx
        v[1:-1, 1:-1] = v_star[1:-1, 1:-1] - (dt / rho) * dp_dy
        apply_velocity_bcs(u, v)

        residual_l2 = float(
            np.sqrt(np.mean((u - u_prev) ** 2 + (v - v_prev) ** 2)) / max(u0, 1e-12)
        )
        if it >= min_warmup and residual_l2 <= float(tol):
            converged = True
            break

    # Final diagnostics using scipy.ndimage stencil
    div_final = (
        (u[1:-1, 2:] - u[1:-1, :-2]) / (2.0 * dx)
        + (v[2:, 1:-1] - v[:-2, 1:-1]) / (2.0 * dy)
    )
    div_l2 = float(np.sqrt(np.mean(div_final ** 2)))
    lap_p = scipy_ndimage.convolve(p, lap_kernel, mode='nearest')[1:-1, 1:-1]
    poisson_res_l2 = float(np.sqrt(np.mean((lap_p - rhs[1:-1, 1:-1]) ** 2)))

    speed = np.hypot(u, v)
    max_velocity_ms = float(np.max(speed))
    if mode_clean == 'channel':
        pressure_drop_pa = float(np.mean(p[1:-1, 0]) - np.mean(p[1:-1, -1]))
    else:
        pressure_drop_pa = float(np.max(p) - np.min(p))

    return {
        'discipline': 'cfd_incompressible_2d',
        'verification_level': 'verified_numerical_cfd' if converged else 'unconverged_numerical_cfd',
        'is_engineering_verified': converged,
        'solver_backend': 'scipy.ndimage+numpy_projection',
        'mode': mode_clean,
        'grid_shape': [ny_i, nx_i],
        'reynolds_number': float(reynolds),
        'pressure_drop_pa': pressure_drop_pa,
        'max_velocity_ms': max_velocity_ms,
        'divergence_l2': div_l2,
        'poisson_residual_l2': poisson_res_l2,
        'residual_l2': residual_l2,
        'converged': converged,
        'iterations': iters_done,
        'assumptions': [
            '2D steady-target laminar incompressible Newtonian fluid',
            'Uniform Cartesian grid with explicit upwind advection and central diffusion',
            'No-slip impermeable walls; zero-gradient outlet for channel mode',
            'No turbulence closure, buoyancy, or thermal compressibility',
        ],
        'convergence': {
            'converged': converged,
            'residual_l2': residual_l2,
            'divergence_l2': div_l2,
            'poisson_residual_l2': poisson_res_l2,
            'tolerance': float(tol),
            'iterations': iters_done,
            'max_iters': int(max_iters),
            'dt_s': dt,
        },
        'engineering_disclaimer': SIMULATION_DISCIPLINES['cfd_incompressible_2d']['default_disclaimer'],
    }


def solve_kinematic_linkage(
    *,
    link_lengths_m: Sequence[float],
    joint_angles_rad: Sequence[float],
    base_xy: tuple[float, float] = (0.0, 0.0),
) -> dict[str, Any]:
    """Compute ideal rigid-body planar forward kinematics (`unverified_kinematics_only`)."""
    if not isinstance(link_lengths_m, (list, tuple)) or len(link_lengths_m) < 1:
        raise ScientificSolverError('link_lengths_m must contain at least 1 positive link length')
    if len(link_lengths_m) != len(joint_angles_rad):
        raise ScientificSolverError('link_lengths_m and joint_angles_rad must have equal length')

    lengths = [float(L) for L in link_lengths_m]
    angles = [float(a) for a in joint_angles_rad]
    if any(L <= 0 or not math.isfinite(L) for L in lengths):
        raise ScientificSolverError('All link_lengths_m must be positive and finite')
    if any(not math.isfinite(a) for a in angles):
        raise ScientificSolverError('All joint_angles_rad must be finite')

    x, y = float(base_xy[0]), float(base_xy[1])
    cum_angle = 0.0
    joint_positions: list[list[float]] = [[x, y]]
    for L, theta in zip(lengths, angles):
        cum_angle += theta
        x += L * math.cos(cum_angle)
        y += L * math.sin(cum_angle)
        joint_positions.append([x, y])

    return {
        'discipline': 'kinematic_ideal',
        'verification_level': 'unverified_kinematics_only',
        'is_engineering_verified': False,
        'solver_backend': 'analytic_rigid_kinematics',
        'joint_positions_m': joint_positions,
        'end_effector_xy_m': [x, y],
        'end_effector_angle_rad': cum_angle,
        'assumptions': [
            'Rigid zero-deformation links',
            'Zero joint clearance, backlash, or friction',
            'Purely geometric motion; no force, torque, stress, or fluid evaluation',
        ],
        'convergence': {
            'applicable': False,
            'converged': True,
            'closure_error_m': 0.0,
        },
        'engineering_disclaimer': SIMULATION_DISCIPLINES['kinematic_ideal']['default_disclaimer'],
    }


def solve_educational_approximation(
    *,
    concept: str,
    inputs: dict[str, float],
) -> dict[str, Any]:
    """Provide a simplified conceptual calculation explicitly labeled as an educational approximation."""
    kind = str(concept or '').strip().lower()
    if kind == 'cantilever_tip_deflection':
        F = float(inputs['load_n'])
        L = float(inputs['length_m'])
        E = float(inputs['E_pa'])
        I = float(inputs['moment_of_inertia_m4'])
        if L <= 0 or E <= 0 or I <= 0:
            raise ScientificSolverError('L, E, and I must be positive')
        delta = (F * (L ** 3)) / (3.0 * E * I)
        estimate = {'tip_deflection_m': delta}
    elif kind == 'reynolds_estimate':
        rho = float(inputs['density_kg_m3'])
        v = float(inputs['velocity_ms'])
        D = float(inputs['characteristic_length_m'])
        mu = float(inputs['dynamic_viscosity_pa_s'])
        if rho <= 0 or D <= 0 or mu <= 0:
            raise ScientificSolverError('rho, D, and mu must be positive')
        re_num = (rho * abs(v) * D) / mu
        regime = 'laminar' if re_num < 2300.0 else ('transitional' if re_num < 4000.0 else 'turbulent')
        estimate = {'reynolds_number': re_num, 'flow_regime': regime}
    else:
        raise ScientificSolverError(f'Unsupported educational approximation concept {concept!r}')

    return {
        'discipline': 'educational_approximation',
        'verification_level': 'educational_approximation_only',
        'is_engineering_verified': False,
        'solver_backend': 'closed_form_conceptual_formula',
        'concept': kind,
        'estimate': estimate,
        'assumptions': [
            'Idealized 1D textbook formula without boundary-layer or 3D geometry discretization',
            'Not suitable for structural certification or safety-critical design',
        ],
        'convergence': {'applicable': False, 'converged': True},
        'engineering_disclaimer': SIMULATION_DISCIPLINES['educational_approximation']['default_disclaimer'],
    }


__all__ = [
    'REQUIRED_OUTPUT_FIELDS',
    'SIMULATION_DISCIPLINES',
    'ScientificSolverError',
    'SimulationContractError',
    'SolverSingularityError',
    'solve_cfd_channel_2d',
    'solve_educational_approximation',
    'solve_fem_truss_2d',
    'solve_kinematic_linkage',
    'validate_simulation_output',
]
