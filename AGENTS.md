# Working on OASS

Keep builds, tests and experiment commands self-contained in a fresh checkout.
Document every external input with its public source, version and digest.
Keep machine-specific paths, database clusters, credentials and generated
caches out of source control. Use a configurable run directory.

Read PROTOCOL.md before changing experimental semantics. Keep the exhaustive
reference implementation independent of optimized scoring code. Add a regression
test when fixing a discrepancy. Run the README test command before committing.
Report the exact validation scope and any missing observations.
