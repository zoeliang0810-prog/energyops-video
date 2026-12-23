# EnergyOps core source archive

Generic scheduling, verification, data-quality, Agent, and workflow source.
Private meter/room maps, observed data, local environment files, private
fixtures, and audit outputs are deliberately excluded. `load_data.py` and
several private review scripts remain local. The Stage B narrative uses a
generic selected-submeter description rather than the private panel count.

This is a source archive, not a complete operational dataset or a claim that
all original integration tests can run without private fixtures. Tests which
load excluded source data/configuration require those inputs separately.
Source `src/` on PYTHONPATH; dependencies are declared in pyproject.toml.
The solver additionally requires CVXPY and a supported solver such as HiGHS.
No output is executable equipment control.
