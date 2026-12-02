FROM python:3.12-slim
WORKDIR /app
COPY server.py ichimoku.py telegram_alerts.py telegram_setup.py research_report.py index.html dashboard.js ./
ENV PYTHONUNBUFFERED=1 PORT=8000 DATA_DIR=/data
EXPOSE 8000
CMD ["python", "server.py"]
