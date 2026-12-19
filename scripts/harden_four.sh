#!/usr/bin/env bash
# Run after the Tiny Tapeout tool has generated src/config_merged.json.
# Use the tested Linux ARM64 build on the runner as well as Apple Silicon.
set -euo pipefail
revision=e73adb4045731ddec21634146d536380057f6a26
pdk=ihp-sg13cmos5l
image=ghcr.io/librelane/librelane@sha256:84a34324e875d3ded7d0009a0e60b81fc50cf1bfa471b37aee256f47fac530aa
mkdir -p .cache/pdk
curl -fsSL --retry 4 "https://codeload.github.com/IHP-GmbH/IHP-Open-PDK/tar.gz/$revision" -o .cache/ihp.tar.gz
echo "8fb03c4b7183b5dd37aee2fa290f4763fdd6c4d216aaa24f859155688e21e1d2  .cache/ihp.tar.gz" | sha256sum -c -
tar -xzf .cache/ihp.tar.gz --strip-components=1 -C .cache/pdk "IHP-Open-PDK-$revision/$pdk" "IHP-Open-PDK-$revision/ihp-sg13g2"
echo "IHP-Open-PDK $revision" >".cache/pdk/$pdk/SOURCES"
mkdir -p runs
mkdir runs/wokwi
test -s src/config_merged.json
docker run --rm --network none --platform linux/arm64 -v "$PWD:/work" -w /work \
  -e PDK_ROOT=/work/.cache/pdk -e PDK="$pdk" -e PYTHONDONTWRITEBYTECODE=1 \
  "$image" python3 -m librelane --manual-pdk --pdk-root /work/.cache/pdk --pdk "$pdk" \
  --run-tag wokwi --force-run-dir /work/runs/wokwi --hide-progress-bar -j 5 src/config_merged.json
# The container runs as root. TT writes commit metadata into final/ on the host.
if [[ ! -w runs/wokwi/final ]]; then
  sudo chown "$(id -u):$(id -g)" runs/wokwi/final
fi
python3 scripts/check_physical.py runs/wokwi
# Package the real run and actual revisions in the format expected by tt-support-tools.
PYTHONPATH=tt python3 - <<'PY'
import json, os, subprocess
from pathlib import Path
from librelane_utils import write_pdk_json
from tech import tech_map

def git(*args):
    return subprocess.check_output(['git',*args],text=True).strip()
run=Path('runs/wokwi')
cfg=json.loads((run/'resolved.json').read_text())
cfg['PDK_ROOT']=str(Path('.cache/pdk').resolve())
write_pdk_json(tech_map[cfg['PDK']],cfg,str(run/'pdk.json'))
meta={'app':'Tiny Tapeout '+git('-C','tt','rev-parse','HEAD'),
      'repo':git('remote','get-url','origin'), 'commit':git('rev-parse','HEAD'),
      'workflow_url':os.environ['GITHUB_SERVER_URL']+'/'+os.environ['GITHUB_REPOSITORY']+'/actions/runs/'+os.environ['GITHUB_RUN_ID']}
(run/'final/commit_id.json').write_text(json.dumps(meta,indent=2)+'\n')
PY
