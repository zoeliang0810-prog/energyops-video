# Latest local Demo source archive

Browser optimizer, UI, adapters, local serving tools, and tests are preserved.
Original trained forecasts, reference data arrays, private 3D scene, local
hosting configuration and recordings are excluded. This folder is a source
backup, not a standalone deployment bundle: the original full UI/test harness
requires data files intentionally absent here. Do not fabricate missing input
as measured data. The existing public Demo at repository root is unchanged.

Dependency-free algorithm checks: `node tests/optimizer.test.cjs` and
`node tests/engine.test.cjs`. Restore any approved private inputs locally to
run the original complete integration suite. Public synthetic 3D source is
available separately in ../../models/campus3d/.
