#!/usr/bin/env bash
# Purpose: thin shell for launch.py (logic lives there)
# Usage: ./launch.sh <role> [--card <id or path>] [--name <session>] [--dry-run]
# Exit codes: 0 launched | 1 refused | 2 failed
exec python3 "$(dirname "$0")/launch.py" "$@"
