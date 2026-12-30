#!/usr/bin/env bash
set -euo pipefail

# Fetch and pin ProjectTest (MultiFileTest) benchmark for PyMutRoute (P1.3).
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
THIRD_PARTY_DIR="${REPO_ROOT}/third_party"
PROJECTTEST_DIR="${THIRD_PARTY_DIR}/ProjectTest"
PROJECTTEST_URL="https://github.com/YiboWANG214/ProjectTest.git"
PROJECTTEST_COMMIT="a893144b017c"

mkdir -p "${THIRD_PARTY_DIR}"

if [ -d "${PROJECTTEST_DIR}/.git" ]; then
    echo "[fetch_benchmarks] Updating existing ${PROJECTTEST_DIR}..."
    git -C "${PROJECTTEST_DIR}" fetch --all --tags --quiet
else
    echo "[fetch_benchmarks] Cloning ${PROJECTTEST_URL} -> ${PROJECTTEST_DIR}..."
    git clone "${PROJECTTEST_URL}" "${PROJECTTEST_DIR}"
fi

echo "[fetch_benchmarks] Checking out pinned commit ${PROJECTTEST_COMMIT}..."
git -C "${PROJECTTEST_DIR}" checkout --quiet "${PROJECTTEST_COMMIT}"

ACTUAL_COMMIT="$(git -C "${PROJECTTEST_DIR}" rev-parse HEAD)"
echo "[fetch_benchmarks] ProjectTest ready at commit: ${ACTUAL_COMMIT}"

PYTHON_DATASET_DIR="${PROJECTTEST_DIR}/dataset/Python"
if [ ! -d "${PYTHON_DATASET_DIR}" ]; then
    echo "[fetch_benchmarks] ERROR: Expected directory ${PYTHON_DATASET_DIR} not found!" >&2
    exit 1
fi

PROJECT_COUNT="$(find "${PYTHON_DATASET_DIR}" -mindepth 1 -maxdepth 1 -type d | wc -l)"
echo "[fetch_benchmarks] Found ${PROJECT_COUNT} Python projects in ${PYTHON_DATASET_DIR}."
