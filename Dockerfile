# =============================================================================
# ChainVault FinOps — Web Service Dockerfile
# Follows CSC418 best practices: slim base, cached dependency layer,
# least-privilege non-root user, 0.0.0.0 binding, and built-in HEALTHCHECK.
# =============================================================================

FROM python:3.11-slim

# Prevent Python from writing .pyc files and enable unbuffered logs (for docker logs / kubectl logs)
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    CV_HOST=0.0.0.0 \
    PORT=5000

WORKDIR /app

# 1. Install dependencies first (cached layer — only re-runs when requirements.txt changes)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2. Copy application source code
COPY cvf/ ./cvf/
COPY scripts/ ./scripts/
COPY witness/ ./witness/

# 3. Create non-root user (least-privilege security practice) and writable backup folder
RUN useradd --create-home --shell /bin/bash appuser \
    && mkdir -p /app/backups \
    && chown -R appuser:appuser /app

USER appuser

# 4. Document container port (published via -p 5000:5000 or K8s Service)
EXPOSE 5000

# 5. Built-in healthcheck using Python stdlib (no curl needed)
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/health', timeout=3)" || exit 1

# 6. Start web app bound to 0.0.0.0 so external / proxy traffic can reach it
CMD ["python", "-m", "scripts.docker_entrypoint"]
