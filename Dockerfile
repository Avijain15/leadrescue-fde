FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY README.md architecture.md agent.md ./
RUN mkdir -p data
ENV LEADRESCUE_DB_PATH=/app/data/leadrescue.db
EXPOSE 8766
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8766"]
