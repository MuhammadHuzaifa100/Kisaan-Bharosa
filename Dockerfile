FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Pillow and bcrypt ship wheels, but keep the toolchain so the build survives a platform
# without one.
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# The container has no reason to run as root, and the writable paths have to be owned by
# the account it drops to.
RUN useradd --create-home --uid 10001 kisaan \
    && mkdir -p /app/static/uploads \
    && chown -R kisaan:kisaan /app
USER kisaan

EXPOSE 8000

# Render (and most container hosts) assign the port at run time and route to it, so the
# process has to listen on $PORT rather than a hardcoded 8000. The fallback keeps
# `docker run -p 8000:8000` working locally with no PORT set.

# /health answers 200 with the database state in the body, so this checks that the
# process is serving rather than that the disk is idle at that instant.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os,urllib.request,sys; port=os.environ.get('PORT','8000'); sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:%s/health' % port, timeout=4).status == 200 else 1)"

CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
