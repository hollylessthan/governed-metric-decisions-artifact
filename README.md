# Governed Metric Decisions — Reproduction Artifacts

## ICAD 2027: Execute, Clarify, or Reject?

The [ICAD reproducibility package](icad2027/) supports the study of pre-execution decisions for governed metric requests. It verifies frozen request-reference results, governance pairs, split and time sensitivities, candidate-rule diagnostics, nominal paired sign tests and all eight manuscript tables without fresh model calls.

Run with Python 3.10 or newer:

    cd icad2027
    python -B reproduce.py
    python -B scripts/icad_2027_paper_tables.py --check

The package reproduces saved scored records, not a complete raw provider replay or candidate-conditioned semantic adjudication. See its [README](icad2027/README.md) for scope, file provenance and interpretation. The repository is licensed under [Apache-2.0](LICENSE).

## Historical AGENT 2027 artifact

The earlier artifact and its published v1.1.0 release remain unchanged; see the [historical README](README-agent-2027.md) and [archived release DOI](https://doi.org/10.5281/zenodo.23652173). That release is distinct from the ICAD analysis.
