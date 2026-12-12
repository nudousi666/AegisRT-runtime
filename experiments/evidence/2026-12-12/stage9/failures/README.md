# Preserved failure evidence

Earlier Windows/exploratory runs are intentionally retained under
`experiments/evidence/2026-12-03/continued/` and test failure logs under
`experiments/evidence/` rather than deleted. This stage's control run
requires cgroup v2; unavailable hosts are recorded as unavailable, not
as successful isolation.
