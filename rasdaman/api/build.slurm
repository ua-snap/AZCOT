#!/bin/bash
#SBATCH --job-name=azcot-api-coverages
#SBATCH --partition=t1small
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=02:00:00
#SBATCH --output=/import/beegfs/CMIP6/jdpaul3/azcot_preprocess/logs/api_coverages_%j.log
# Build the four AZCOT API coverages + recipes into <OUT_ROOT>/rasdaman_api/, then validate them.
# AUDIT_REPO: a clone of github.com/ua-snap/rasdaman-audit (for the "into" scan and tile_calc); skipped if absent.
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:-/import/home/jdpaul3/AZCOT/rasdaman/api}"
AUDIT_REPO=${AUDIT_REPO:-/import/home/jdpaul3/tmp/rasdaman-audit}
PY=${PY:-/import/home/jdpaul3/micromamba/envs/azcot-preprocess/bin/python}
echo "== build ($(date))";    $PY build.py
echo "== validate ($(date))"; $PY validate.py --audit-repo "$AUDIT_REPO"
echo "== done ($(date))"
