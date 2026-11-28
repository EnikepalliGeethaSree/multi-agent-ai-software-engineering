#!/bin/bash
# Runs inside the Docker sandbox. /work = isolated copy of the buggy commit, /bug = BugsInPy bug folder
# (read-only), /harness = this folder (read-only), /out = results. Network is used only for pip.
set -u
# copy the isolated source into the container filesystem: bind mounts from Windows are slow for large trees
cp -a /work /w && cd /w
LOG=/out/setup.log
: > "$LOG"
export PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_INPUT=1

# 1. the bug's pinned requirements, one by one without dependency resolution (BugsInPy freezes the env)
if [ -f /bug/requirements.txt ]; then
  python /harness/decode.py /bug/requirements.txt | grep -vE '^\s*(#|-e|$)' > /tmp/req.txt
  if ! pip install --no-deps -r /tmp/req.txt >> "$LOG" 2>&1; then
    : > /tmp/failed.txt
    while read -r req; do
      pip install --no-deps "$req" >> "$LOG" 2>&1 || echo "$req" >> /tmp/failed.txt
    done < /tmp/req.txt
    # slim images have no compiler: install one and retry the requirements that failed (e.g. psutil, Twisted)
    if grep -vqiE '^(pywin32|pkg-resources)' /tmp/failed.txt 2>/dev/null; then
      (apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev) >> "$LOG" 2>&1 \
        || (sed -i 's#deb.debian.org#archive.debian.org#g; /security/d' /etc/apt/sources.list 2>/dev/null; \
            apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev) >> "$LOG" 2>&1
      while read -r req; do
        pip install --no-deps "$req" >> "$LOG" 2>&1 || echo "REQ_FAIL $req" >> "$LOG"
      done < /tmp/failed.txt
    fi
  fi
fi
# 2. the bug's setup script; `setup.py install` becomes an editable install so the measured code is /work
if [ -f /bug/setup.sh ]; then
  python /harness/decode.py /bug/setup.sh | while read -r line; do
    [ -z "$line" ] && continue
    line=$(echo "$line" | sed -E 's#python3? setup.py install#pip install --no-deps -e .#')
    echo "SETUP: $line" >> "$LOG"
    bash -c "$line" >> "$LOG" 2>&1 || echo "SETUP_FAIL $line" >> "$LOG"
  done
fi
python -c "import pytest" 2>/dev/null || pip install pytest >> "$LOG" 2>&1
pip install "coverage>=5,<7.3" >> "$LOG" 2>&1 || pip install "coverage>=5" >> "$LOG" 2>&1
python -m pytest --version >> "$LOG" 2>&1
python -m coverage --version >> "$LOG" 2>&1

cat > /tmp/covrc <<'EOF'
[run]
relative_files = True
source = .
EOF
export PYTHONPATH="/harness:/w:${BUG_PYTHONPATH:-}"
export OCHIAI_OUTCOMES=/out/outcomes.json
# 3. the bug's test file(s), with per-test coverage contexts
timeout "${TEST_TIMEOUT:-1500}" python -m coverage run --rcfile=/tmp/covrc -m pytest $TEST_FILES \
  -p ochiai_plugin -p no:cacheprovider -o addopts= -q > /out/pytest.log 2>&1
echo "PYTEST_EXIT $?" >> "$LOG"
python -m coverage json --rcfile=/tmp/covrc --show-contexts -i -o /out/coverage.json >> "$LOG" 2>&1
echo "DONE" >> "$LOG"
