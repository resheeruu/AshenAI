FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV DB_PATH=/data/ashen.db
# Mount a persistent volume at /data or you lose everything on redeploy.
CMD ["python", "main.py"]
