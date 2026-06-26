#!/bin/bash -l
#SBATCH -D ./
#SBATCH -o logs/slurm_%j.out
#SBATCH -e logs/slurm_%j.err
#SBATCH -J ssb_t3
#SBATCH --time=02:00:00
#SBATCH --nodes=1
#SBATCH --partition="gpu1"
#SBATCH --gres=gpu:h200:1
#SBATCH --ntasks-per-node=1
#SBATCH --cpus-per-task=12
#SBATCH --mem-per-gpu=250000
# -----------------------------------------------------------------------------
# Tier-3 direct ATE forecast (16 interventions x 13 outcomes = 208 rows, K=30,
# no control row). Llama-3.3-70B, 1x H200 FP8 (TP=1). Writes the single ATE CSV
# to predictions/.
#   sbatch src/silicon_sampling/slurm/submit_t3.sbatch
# -----------------------------------------------------------------------------
set -euo pipefail

MODEL="${MODEL:-llama33-70b}"
TP_SIZE="${TP_SIZE:-1}"
OUT="${OUT:-predictions/vkriegmair_T3_primary_v1.csv}"
EXTRA_ARGS="${EXTRA_ARGS:-}"

export TENSOR_PARALLEL_SIZE="${TP_SIZE}"

if [ -z "${HF_TOKEN:-}" ] && [ -f "${HOME}/.hf_token" ]; then
    HF_TOKEN="$(tr -d '\r\n' < "${HOME}/.hf_token")"
fi
export HF_TOKEN="${HF_TOKEN:-}"

export HF_HOME="/dais/fs/scratch/${USER}/hf_cache"
export TRANSFORMERS_CACHE="${HF_HOME}/hub"
mkdir -p "${HF_HOME}" logs outputs predictions

CONTAINER="${CONTAINER:-${HOME}/containers/vllm-openai_latest.sif}"
PROJECT_DIR="$(pwd)"

module purge
module load apptainer/1.4.1

apptainer exec --nv \
    --bind "${PROJECT_DIR}:${PROJECT_DIR}" \
    --bind "${HF_HOME}:${HF_HOME}" \
    --env HF_TOKEN="${HF_TOKEN:-}" \
    --env HUGGING_FACE_HUB_TOKEN="${HF_TOKEN:-}" \
    --env HF_HOME="${HF_HOME}" \
    --env TENSOR_PARALLEL_SIZE="${TP_SIZE}" \
    "${CONTAINER}" \
    bash -c "PYTHONPATH=src python3 -m silicon_sampling.generate_t3 \
        --model ${MODEL} --out ${OUT} ${EXTRA_ARGS}"
