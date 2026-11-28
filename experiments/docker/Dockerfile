# PyMutRoute Experimental Benchmark Environment (P1.3)
# Base: Python 3.11 on Debian Bookworm for broad wheel compatibility across
# ProjectTest, Pynguin 0.48.0, mutmut 3.8.1, and pytest-cov 7.1.0.
FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    build-essential \
    curl \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Pin core testing, coverage, mutation, and SBST baseline tools
RUN pip install --upgrade pip && \
    pip install \
        "pytest>=8.0,<9.0" \
        "pytest-cov==7.1.0" \
        "pytest-timeout>=2.3.1" \
        "mutmut==3.8.1" \
        "pynguin==0.48.0" \
        "coverup==0.6.3" \
        "numpy<2.0" \
        "scipy" \
        "text_unidecode" \
        "rlcard" \
        "rapidfuzz" \
        "python-Levenshtein" \
        "Pillow" \
        "pytest-mock" \
        "hypothesis" \
        "responses"

WORKDIR /workspace

CMD ["bash"]
