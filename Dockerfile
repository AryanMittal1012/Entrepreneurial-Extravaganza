FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 APP_DB=/data/operations.sqlite3
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --system --uid 10001 sponsor && mkdir /data && chown sponsor /data
COPY *.py ./
COPY static ./static
COPY ["Sponsor Dataset.xlsx", "./"]
USER sponsor
EXPOSE 8080
CMD ["waitress-serve","--listen=0.0.0.0:8080","--threads=4","--max-request-body-size=7000000","app:application"]
