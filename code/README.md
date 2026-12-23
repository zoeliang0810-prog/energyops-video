# Public source backup — 2026-12-23

- demo/: latest local interactive Demo source, without embedded datasets.
- energyops-core/: generic Python algorithms, verification and workflows.
- dashboard/: unchanged application source, excluding private reviewed data.

These folders are source archives. They do not replace the existing root
Demo, deploy a new dashboard, or publish any school telemetry. Private SQL,
CSVs, meter identifiers, site review maps, records, traces, notebooks, local
paths, credentials, compiled private views and original datasets are omitted.
Selected integration tests therefore still require private/local fixtures.
See each archive README and VALIDATION.md for the checks actually performed.

Only local files whose complete content is verified in the new main commit
are eligible for removal. Privacy-edited originals and private inputs stay
local. Recover public source from this repository before resuming development
or running retained private scripts that import archived public modules.
