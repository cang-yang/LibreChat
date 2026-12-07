FROM python:3.12-slim-bookworm

RUN pip install --no-cache-dir mcp==1.30.0 wasi-python==0.1.7

WORKDIR /app
COPY server.py /app/server.py
RUN install -d -m 0700 -o 65532 -g 65532 /opt/wasi-cache
ENV HOME=/tmp PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 WASI_PYTHON_CACHE=/opt/wasi-cache
USER 65532:65532
RUN python -c "from server import execute; result = execute('print(1729)'); assert result['stdout'].strip() == '1729', result"
EXPOSE 8765
CMD ["python", "/app/server.py"]
