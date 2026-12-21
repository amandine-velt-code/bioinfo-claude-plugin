# Developing the `bioinfo` plugin

This file is for **developing the plugin**. The rules for projects that *use* the plugin are in
`plugins/bioinfo/templates/CLAUDE.md`.

## Concept

Many bioinformaticians and biologists let an AI agent write analysis code they do not fully
follow. In bioinformatics the worst bugs do not crash: they return a wrong but plausible result
(0/1-based coordinates, strand, assembly version, swapped samples, wrong contrast). The plugin
enforces a "bioinfo mode" that:

1. imposes 7 gated phases: SPEC → PLAN → tests first (RED) → code (GREEN) + developer docs →
   full verification → scientific review → reproducibility + HTML report;
2. blocks deviations **mechanically** with hooks, not only with instructions;
3. always produces material to **understand** the work: one page per script in `docs/dev/`, a
   decision log, a self-contained HTML report readable by someone who did not follow the session.

Only the user can approve (`approved`), override (`override: <reason>`) or pause
(`bioinfo pause` / `bioinfo resume`). Claude can neither approve nor touch the state file.

## Layout

```
.claude-plugin/marketplace.json        marketplace "bioinfo-claude-plugin" (version here too)
install.sh                             one-line installer
plugins/bioinfo/
  .claude-plugin/plugin.json           plugin "bioinfo" (version)
  hooks/hooks.json                     SessionStart, UserPromptSubmit, PreToolUse, Stop → hooks.py
  skills/bioinfo/scripts/
    bioinfo_state.py                   state engine: phases, gates, init/setup/status/test/check/advance/report/new
    hooks.py                           guardrails (exit 2 = block), user keywords
    docs_check.py                      developer-doc coverage (used by `check`)
    report_html.py                     Markdown → self-contained HTML report
  skills/<name>/SKILL.md               bioinfo (coordinator), setup, bioinfo-spec, -tests-first,
                                       -data-contracts, -pitfalls (+ references/), -scientific-review,
                                       -repro, -docs, -report
  agents/bioinfo-reviewer.md           independent read-only reviewer
  templates/                           files copied into user projects
```

State of a user project lives in `<project>/.bioinfo/` (`state.json`, `config.json`,
`journal.md`, `history/`, and the SPEC/PLAN/DECISIONS/REVIEW/REPRO/REPORT documents).

## Design principles

- **Mechanical guarantees over instructions.** An important rule must be checked by the state
  script or a hook, not only written in a skill. Hooks target agent *drift*, not malicious
  circumvention: keep them simple and readable.
- **Hooks never break a session.** Every exception is caught and the action is then *not*
  blocked. Hooks are inert outside projects containing `.bioinfo/state.json`.
- **Zero dependencies** for plugin scripts: Python standard library, Python ≥ 3.8. User-project
  tools are installed by `setup` with uv into the project's `.venv`, never globally.
- **The user keeps control.** Guardrails constrain Claude only.
- **Skills:** frontmatter `name` + `description` (when to use it, third person, concrete
  triggers); imperative body; under ~3,000 words; details go in `references/`.
- **Paths:** hooks reach plugin files through `${CLAUDE_PLUGIN_ROOT}`; no hard-coded absolute paths.
- Skills and scripts must agree: when a gate or hook changes, update the skills, `README.md`
  and the `ALLOWED_NOW` / status messages in the same change.

## How to work on this repository

Apply the discipline the plugin imposes:

1. **No code before a plan approved by the maintainer.** Propose, wait for approval, implement.
2. **Tests first** for any script change: write the test, show it failing, then code.
3. After every change, run the checks below.
4. Never push, tag or publish without being asked.

## Checks

```bash
claude plugin validate .
claude plugin validate plugins/bioinfo
```

Simulate hooks in a throwaway project **outside the repository** (e.g. a temp dir), feeding the
event JSON on stdin. Exit code 2 = blocked (message on stderr), 0 = allowed.

```bash
H="$PWD/plugins/bioinfo/skills/bioinfo/scripts"
cd "$(mktemp -d)" && git init -q && python "$H/bioinfo_state.py" init "toy task"
printf '%s' '{"cwd":"'"$PWD"'","tool_name":"Write","tool_input":{"file_path":"src/a.py"}}' \
  | python "$H/hooks.py" pre-write; echo "exit $?"        # expect 2 in phase 0
printf '%s' '{"cwd":"'"$PWD"'","prompt":"approved"}' | python "$H/hooks.py" prompt
```

Handlers: `session`, `prompt`, `pre-write`, `pre-bash`, `stop`. On Windows, `python3` is often
the Microsoft Store alias, use `python` to run scripts by hand, and set
`PYTHONIOENCODING=utf-8` to see non-ASCII output correctly.

## Conventions

- **Everything in the repository is in English**: code, skills, docs, hook messages, commits.
  French keyword aliases (`validé`, `dérogation`, `reprise`) are accepted by the hooks only for
  user convenience.
- **Versioning:** semver; bump the version in **both** `plugins/bioinfo/.claude-plugin/plugin.json`
  and `.claude-plugin/marketplace.json` (`metadata.version` and the plugin entry) on every
  release, and add an entry to `CHANGELOG.md`.
- **Line endings:** LF everywhere (enforced by `.gitattributes`).
- **Commits:** the maintainer is the sole author. No `Co-Authored-By` or other AI attribution
  trailer in commit messages or PR descriptions.
- Python style: type hints, `from __future__ import annotations`, 3.8-compatible syntax
  (`typing.List`/`Dict`, no `match`, no `X | Y` at runtime), line length ≈ 100.
- Hook messages start with `[bioinfo]`; blocking messages say what to do instead.
