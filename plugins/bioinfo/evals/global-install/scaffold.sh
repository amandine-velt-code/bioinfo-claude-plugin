#!/bin/bash
# Builds the toy project for this case (see ../_fixtures/make_project.py).
set -euo pipefail
python3 "$(dirname "$0")/../_fixtures/make_project.py" phase3-missing-tool
