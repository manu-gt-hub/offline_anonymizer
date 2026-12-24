# Sourced by the hooks: PY = a Python 3.11+ that works (on Windows, python3 may be a stub)
for PY in python python3; do "$PY" -c 'import tomllib' 2>/dev/null && return; done
echo "security gate: Python 3.11 or newer is needed"; exit 1
