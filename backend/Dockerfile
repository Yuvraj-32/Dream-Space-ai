# DreamSpace AI backend — CPU-only inference (no GPU needed).
#
# Build from the REPOSITORY ROOT, because the AutoCAD code lives outside backend/:
#
#   docker build -f backend/Dockerfile -t dreamspace-backend .
#
# Builds a self-contained image: base deps, the AutoCAD (.dwg) converter, the ML
# engine (torch CPU + CubiCasa5k model code + pretrained weights), and a pre-warmed
# EasyOCR model cache, so the container never depends on reaching Google Drive /
# GitHub / the EasyOCR CDN again after build time. See ../DEPLOYMENT.md.

# ── LibreDWG's dwg2dxf, compiled from source (works on both Intel and ARM servers) ──
FROM python:3.12-slim AS libredwg
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential ca-certificates curl pkg-config xz-utils \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src
RUN curl -fsSL -o libredwg.tar.xz \
        https://github.com/LibreDWG/libredwg/releases/download/0.14/libredwg-0.14.tar.xz \
    && echo "62ebb73b984f865960f20ed26619ea5f8789d5e3fd088fa40a2598384da81275  libredwg.tar.xz" | sha256sum -c - \
    && tar xf libredwg.tar.xz --strip-components=1 \
    && ./configure --disable-bindings --disable-shared --disable-docs --prefix=/opt/libredwg \
    && make -j"$(nproc)" \
    && make install

FROM python:3.12-slim

# opencv-python-headless still needs a couple of runtime libs even without
# GUI support; git is needed to clone the CubiCasa5k model repo.
RUN apt-get update && apt-get install -y --no-install-recommends \
    git libglib2.0-0 libsm6 libxext6 libxrender1 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=libredwg /opt/libredwg/bin/dwg2dxf /usr/local/bin/dwg2dxf
RUN dwg2dxf --version

# Same folder layout as the repository: main.py looks for ../cad update folder/backend
WORKDIR /app/backend

# ── Python deps (before the app code, so a code change doesn't reinstall torch) ──
COPY backend/requirements.txt backend/requirements-ml.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir -r requirements-ml.txt \
        --index-url https://download.pytorch.org/whl/cpu \
        --extra-index-url https://pypi.org/simple

# ── ML engine assets (gitignored in the repo; fetched at build time) ──
RUN git clone --depth 1 https://github.com/CubiCasa/CubiCasa5k.git ml/CubiCasa5k
RUN mkdir -p ml/weights && python -m gdown \
    "https://drive.google.com/uc?id=1gRB7ez1e4H7a9Y09lLqRuna0luZO5VRK" \
    -O ml/weights/model_best_val_loss_var.pkl

# Pre-warm EasyOCR's detection/recognition models into the image so the
# first real request doesn't pay a cold download — and so the container
# still works if EasyOCR's model CDN is ever unreachable at runtime.
RUN python -c "import easyocr; easyocr.Reader(['en'], gpu=False)"

# ── App code ──
COPY backend/ ./
COPY ["cad update folder/backend/", "/app/cad update folder/backend/"]

# Make the faster text finder now, so the first visitor doesn't wait for it.
RUN python -c "import easyocr, fast_text; assert fast_text.speed_up(easyocr.Reader(['en'], gpu=False))"

# Stop the build here, not the live server, if the app cannot start.
RUN DREAMSPACE_PRELOAD=0 python -c "import main"
# The same for the AI model: without it the app still answers, but reads plans less well.
RUN python -c "import ml_detector; ml_detector.load_ml_model()"

# Uploaded plans are deleted this many hours after their last use (uploads_cleanup.py).
ENV DREAMSPACE_DELETE_UPLOADS_AFTER_HOURS=1

# Most hosts inject $PORT. Shell form so the ${PORT:-7860} default expands.
EXPOSE 7860
CMD uvicorn main:app --host 0.0.0.0 --port ${PORT:-7860}
