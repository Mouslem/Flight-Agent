FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 TZ=America/Toronto
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY agent ./agent
RUN useradd -u 1000 -m agent && mkdir -p /app/data && chown agent /app/data
USER agent
CMD ["python", "-m", "agent"]
