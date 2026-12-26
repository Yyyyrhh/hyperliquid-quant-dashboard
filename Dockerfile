FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY config.py i18n.py data_hygiene.py execution.py demo_strategy.py backtest_demo.py web_dashboard.py run_demo.py ./
COPY web_ui ./web_ui

RUN useradd -m -u 1000 starter && chown -R starter:starter /app
USER starter

EXPOSE 8090

CMD ["python", "run_demo.py"]
