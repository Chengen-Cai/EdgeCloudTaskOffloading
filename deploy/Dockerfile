FROM python:3.12.7-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 M0_HOST=0.0.0.0 M0_PORT=8011 M0_OUTPUT=/results
WORKDIR /m0
COPY requirements.txt ./
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends iproute2 iperf3 && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir -r requirements.txt
COPY contracts/ contracts/
COPY server/ server/
COPY deploy/shape.sh /m0/shape.sh
CMD ["python","-m","server.network"]
