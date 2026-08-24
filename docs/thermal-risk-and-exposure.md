# Thermal risk and route exposure

HF-05 scores thermal conditions with the approved configuration in
`data/mvp_policy_config.json`. It is a deterministic decision-support calculation,
not a medical heat-health assessment.

For every supported available measure, the engine calculates
`clamp((value - lower) / (upper - lower), 0, 1)`. It then renormalizes the approved
component weights over only the measures available for that condition and takes the
weighted sum. A condition with no available, positively weighted supported measure is
reported as insufficient thermal data.

Route exposure is calculated per segment. The segment's geographic and temporal
midpoints are matched to a thermal sample no more than 2.0 km and 30 minutes away,
using the settings `thermal_risk.spatial_match_tolerance_km` and
`thermal_risk.temporal_match_tolerance_minutes`. If several samples qualify, selection
is deterministic: lowest combined normalized spatial/time distance, then spatial
distance, temporal distance, timestamp, and original condition order.

For scored segments, exposure is `normalized_risk * duration_minutes`. A segment counts
as high heat for its full duration when normalized risk meets
`thermal_risk.high_heat_risk_threshold`; comparison uses an absolute floating-point
tolerance of `1e-12` to preserve that inclusive configured boundary. A missing spatial/time match or insufficient
thermal input never counts as cool; the route result is incomplete and identifies the
unscored segments. `scored_exposure_risk_minutes` and `scored_high_heat_minutes` are
always sums of only scored segments; their corresponding total fields are present only
when every segment is scored. Match reasons use the closed values
`nearest_eligible_sample` and `no_spatial_time_match`.
Every result includes source, freshness, snapshot ID, observation and retrieval times,
and configuration version. Active component weights are normalized to sum to one within
an absolute tolerance of `1e-9`.
