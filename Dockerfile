FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m appuser
COPY orchestrator orchestrator
COPY data data
RUN mkdir runtime && chown appuser:appuser runtime
USER appuser
EXPOSE 8000
CMD ["uvicorn", "orchestrator.api:app", "--host", "0.0.0.0", "--port", "8000"]
