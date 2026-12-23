# Source archive validation — 2026-12-23

Passed on the staged public source:

- JavaScript analytic optimizer checks and 648 synthetic dispatch plans.
- Eight Python unittest cases from test_agent_runtime, test_data_quality and test_verifier.
- Dashboard protected-runtime integrity verifier: 234 files, unchanged infrastructure.
- Python AST parsing, source-file hash/provenance checks and text scans for local user paths, concrete meter identifiers, known private load statistics and common secret formats.

Scope limitations:

- Private ingestion/site maps, concrete meter-review scripts, original model forecasts, carbon reference arrays, reviewed dashboard data and compiled private views were excluded.
- The complete Demo UI/test harness and data-driven integration tests require deliberately excluded inputs. They were not presented as a standalone working deployment.
- A first attempt to include the grid-resilience test module could not import pytest in the available environment. That suite and solver-dependent tests were not run; CVXPY/HiGHS and private fixtures were unavailable.
- The existing root public Demo and current hosting/deployment configuration are not modified by this source archive.

Before deleting a local code file, verify the corresponding remote Git blob and original local SHA-256. Retain privacy-edited originals, private data, final artifacts and local restoration records.
