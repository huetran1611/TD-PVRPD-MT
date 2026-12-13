#!/usr/bin/env bash
set -euo pipefail

output=${1:?Pass the path for the runtime archive}
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
archive="$work/studio.tar.gz"
studio="$work/CPLEX_Studio222"
venv="$work/venv"
bundle="$work/runtime"

echo "Downloading CPLEX Studio 22.2.0 for Linux x86-64 (512 MB)"
curl --fail --silent --show-error --location --retry 3 --retry-all-errors \
  --connect-timeout 20 --max-time 1200 --retry-max-time 1200 --output "$archive" \
  'https://drive.usercontent.google.com/download?id=1jAVhHU7e32aY76_HYr8DJ7V6Z4bfFoGf&export=download&confirm=t'
printf '%s  %s\n' '26138d53f4debe5f9147e43afad8e2767db315c5b29f9d6d34f761b972084e77' "$archive" |
  sha256sum --check
tar -xzf "$archive" -C "$work" CPLEX_Studio222/cplex/bin CPLEX_Studio222/cpoptimizer/bin

python -m venv "$venv"
"$venv/bin/python" -m pip install --disable-pip-version-check 'cplex==22.2.0.0' 'docplex==2.32.264'
# Use IBM's supported upgrade to link the Python API to the Studio runtime.
"$venv/bin/docplex" config --upgrade "$studio"
site_packages=$("$venv/bin/python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')

mkdir -p "$bundle/python" "$bundle/studio/cplex"
cp -a "$site_packages/." "$bundle/python/"
cp -a "$studio/cplex/bin" "$bundle/studio/cplex/"

export PYTHONPATH="$bundle/python"
export CPLEX_STUDIO_DIR222="$bundle/studio"
if [[ -z ${CPLEX_STUDIO_KEY:-} ]]; then
  unset CPLEX_STUDIO_KEY
fi
# Check the packaged runtime rather than the original installation tree.
python - <<'PY'
import cplex
from docplex.mp.model import Model

with Model(name="cplex_ci_smoke_test") as model:
    variables = model.binary_var_list(1001)
    model.add_constraint(model.sum(variables) >= 1)
    model.minimize(model.sum(variables))
    model.parameters.threads.set(1)
    model.set_time_limit(30)
    engine = model.get_cplex().get_version()
    if not engine.startswith("22.2.0"):
        raise SystemExit(f"Expected CPLEX 22.2.0, found {engine}")
    solution = model.solve(log_output=True)
    if solution is None or abs(solution.objective_value - 1) > 1e-6:
        raise SystemExit(f"CPLEX {engine} failed the 1001-variable smoke test: {model.solve_details.status}")
    print(f"CPLEX {engine} / Python API {cplex.__version__}: 1001-variable smoke test passed")
PY

mkdir -p "$(dirname "$output")"
tar -czf "$output" -C "$bundle" python studio
