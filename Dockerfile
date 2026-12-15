FROM python:3.12-slim
WORKDIR /app
COPY . .
EXPOSE 8788
CMD ["python3", "run.py"]
