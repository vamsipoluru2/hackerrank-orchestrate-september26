FROM python:3.14-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements-service.txt .
RUN python -m pip install --no-cache-dir -r requirements-service.txt
COPY *.py ./
USER 10001:10001
CMD ["python", "engine_service.py"]
