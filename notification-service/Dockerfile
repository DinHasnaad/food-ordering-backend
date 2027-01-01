# Dockerfile (notification-service)
# Builds this microservice into its own image (the main API is NOT inside it).
# Build + run with docker compose from the repo root:
#   docker compose up -d --build notification-service

# A small official Python image (Debian "slim" = without extra tools)
FROM python:3.13-slim

# Don't write .pyc files, and print log lines straight away (not held in a buffer)
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

WORKDIR /service

# Install the packages FIRST, in their own layer: Docker re-uses this layer on the next
# build as long as requirements.txt hasn't changed, so a code change builds in seconds
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Then the code
COPY notifications ./notifications

# Don't run as root inside the container (safer if someone breaks in)
RUN useradd --create-home appuser
USER appuser

EXPOSE 8001

# 0.0.0.0 = accept connections from outside the container (the port mapping needs this)
CMD ["uvicorn", "notifications.main:app", "--host", "0.0.0.0", "--port", "8001"]
