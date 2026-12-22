---
name: bioinfo-repro
description: Phase 6 of bioinfo mode - make a bioinformatics analysis or pipeline reproducible and deliverable, recorded in .bioinfo/REPRO.md. Use to pin environments (uv.lock, conda/mamba/pixi, renv.lock), pin containers, record versions, parameters, seeds and checksums, record provenance (git commit in outputs), set up pre-commit and CI (GitHub Actions or GitLab CI), and document how to re-run on a Slurm cluster.
---

# Reproducibility and delivery

Criterion: a colleague, a year from now, on the cluster, can re-run the analysis from the git repository and get the same results (or results whose differences are explained).

The templates mentioned are in the plugin's `templates/` folder (`../../templates/` from this skill's folder).

## Checklist (tick it in REPRO.md)

**Environment**
- Python: `uv` with `uv.lock` committed (the `setup` skill already uses `uv add --dev` when the project has a `pyproject.toml`); otherwise `pixi.lock` or a conda `environment.yml` with pinned versions. No unrecorded `pip install`.
- Command-line tools (samtools, bedtools…): installed with `STATE setup --tools`, locked in `pixi.lock` (committed), one line per tool with its exact version in REPRO.md (e.g. `samtools 1.21 (bioconda, pixi.lock)`). The phase 6 gate checks all three.
- R: `renv` with `renv.lock` committed; R version recorded; Bioconductor release recorded.
- Containers: images pinned by version **and** preferably by digest (`@sha256:`), never `:latest`. Prefer versioned BioContainers / Seqera Containers images.
- Nextflow: minimum version in `manifest.nextflowVersion`, profiles (`slurm`, `apptainer`/`singularity`, `test`), `params` documented in `nextflow_schema.json`.

**Provenance**
- Each important output carries or comes with: git commit of the code (`git rev-parse HEAD`, plus a flag if the working tree is dirty), tool versions (like nf-core's `versions.yml`), effective parameters, date, seed.
- Input checksums (md5/sha256) recorded; references (FASTA, GTF) identified by version and checksum.
- Random seeds fixed, recorded, and passed to every stochastic tool.

**Automated quality**
- `pre-commit` installed (`pre-commit install`) with the provided configuration: ruff, format, mypy, fast tests, blocking large files and secrets. Template: `templates/pre-commit-config.yaml`.
- CI: tests + lint + types on every push; pipeline test on the tiny dataset if runners allow it. Templates: `templates/github-actions.yml`, `templates/gitlab-ci.yml`.
- `.gitignore`: large data, `work/`, `results/`, `.nextflow*`, environments.

**Documentation**
- README: purpose, environment installation, exact re-run command (local and via Slurm/sbatch), expected inputs, produced outputs, indicative runtime and resources, contact.
- `CHANGELOG` or release notes if the tool is shared; licence.
- For a tool meant for colleagues: installation as an environment module (Lmod) or container, and a minimal working example.

**Report**
- Write `.bioinfo/REPORT.md` and render it with `STATE report` (`bioinfo-report` skill). The phase 6 gate requires an HTML report more recent than the code and the `.bioinfo` documents.
- Light profile: REPRO.md is the short template (lock file, each tool's version, re-run command); no REPORT.md or HTML report is required, but offer one if the result will be shown to others.

**Wrap-up**
- `STATE check` green (tests, lint, types, developer docs), then commit (the hook refuses otherwise), then `STATE advance`.
- Suggest a git version tag for a release.
