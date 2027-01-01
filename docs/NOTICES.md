# Rights and distribution scope

Research-authored code that the authors have the right to release is distributed
under [MIT](../LICENSE). Third-party code is not relicensed: its original licenses,
copyright notices and source attribution apply.

The seven research-generated ordinal maps under `samples/` and their metadata
are licensed under [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/legalcode.en),
only to the extent the authors own the corresponding rights. Attribution:
**OASS authors, sample reconstruction maps**, with a link to this repository
and an indication of changes. This authorization covers the maps and metadata,
not the upstream records they identify.

Original benchmark data, queries, truths, sample attribute values and MCV
value-bearing payloads are not distributed by this package. Obtain the upstream
inputs from their provider and verify the declared hashes; users remain
responsible for the applicable upstream terms. Locally generated runtime outputs
can contain those values and are excluded from version control.

PostgreSQL source and modifications to its existing files remain subject to the
PostgreSQL License and copyright notices supplied with that source. The public
build uses the official PostgreSQL 16.14 source; the bundled patch adds research
interfaces without redistributing the full server.

The query/label pickle field definitions follow the public AreCEL benchmark:
`sfu-db/AreCELearnedYet`, commit `aa52da7768023270bad884232972e0b77ec6534a`.
Its [MIT notice](../licenses/AreCEL.txt) is retained. The PostgreSQL
[license](../licenses/PostgreSQL.txt) is included for the minimal patch.
The Join sampler stores the original deterministic hash ranking over all 10,000
possible occurrence IDs. Restricting this ranking to fresh census strata exactly
preserves the frozen sampler, without including historical stratum membership or
private task labels. It is metadata, not workload SQL or a saved Test result.
