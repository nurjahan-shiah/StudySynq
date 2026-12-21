# Combined StudySynq backend, one Render web service.
# Build context: REPO ROOT, with this prototype/ folder copied in as
# combined/ (or adjust paths). Nothing here is pushed yet.
FROM python:3.11-slim
WORKDIR /app
COPY combined/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY shared /shared
COPY services ./services
COPY combined/combined_app.py .
ENV PYTHONUNBUFFERED=1
# Render injects PORT. Health check path: /health
CMD ["python", "-u", "combined_app.py"]
