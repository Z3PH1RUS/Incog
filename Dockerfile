FROM python:3.12-slim

WORKDIR /app

ENV HOST=0.0.0.0 \
    PORT=3000 \
    PYTHONDONTWRITEBYTECODE=1

COPY . .

EXPOSE 3000

CMD ["python", "launch.py"]
