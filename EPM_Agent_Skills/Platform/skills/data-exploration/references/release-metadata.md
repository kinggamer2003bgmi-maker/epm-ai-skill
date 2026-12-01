# Integrated release metadata

Source lineage: EPM Client Library 0.1.15 and data exploration guide 1.0.0-rc.35.
This integrated package changes layout, launcher and authentication ownership.
Original development/live-read/benchmark claims predate these changes and do
not certify this integration.

The domain is `epm-planning`; its supporting guide is
`skills/data-exploration/WORKFLOW.md`. Shared Auth is required.
The package retains business operation contracts, bounded retrieval, complete
POV, write controls and safe diagnostics. It rejects independent credential
providers and uses HTTPS sessions with no automatic request replay.

Release manifests, checksums and source fingerprints must be generated from
the final layout after validation. Offline synthetic tests establish only their
covered local behavior. Live API-owner, platform, host write-control and release
acceptance remain separate work; no such acceptance is claimed here.
