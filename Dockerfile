FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

# Oracle Instant Client 21 (Basic Light): necessário para conectar em Oracle 11g.
# A versão 21 é a última que ainda aceita servidores 11.2; a 23 exige 19c ou superior.
ARG IC_URL=https://download.oracle.com/otn_software/linux/instantclient/2119000/instantclient-basiclite-linux.x64-21.19.0.0.0dbru.zip
RUN apt-get update \
 && apt-get install -y --no-install-recommends libaio1 curl unzip ca-certificates \
 && curl -fsSL -o /tmp/ic.zip "$IC_URL" \
 && unzip -q /tmp/ic.zip -d /opt/oracle \
 && mv /opt/oracle/instantclient_* /opt/oracle/instantclient \
 && rm /tmp/ic.zip \
 && echo /opt/oracle/instantclient > /etc/ld.so.conf.d/oracle-instantclient.conf \
 && ldconfig \
 && apt-get purge -y curl unzip && apt-get autoremove -y \
 && rm -rf /var/lib/apt/lists/*
ENV ORACLE_CLIENT_DIR=/opt/oracle/instantclient

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

# Roda como root de propósito: as pastas dados/ e saida/ montadas do servidor
# precisam ser graváveis sem ajuste de permissão.
RUN mkdir -p /app/dados /app/saida

EXPOSE 8080
CMD ["python", "-m", "app.servico"]
