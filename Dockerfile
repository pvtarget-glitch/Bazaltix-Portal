FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && mkdir data && chown 10001 data
COPY assets/logo.svg assets/
COPY static static
COPY main.py hub_login.py sources.py live.py ./
USER 10001
CMD ["uvicorn","main:app","--host","0.0.0.0","--port","8120","--no-proxy-headers","--no-access-log"]
