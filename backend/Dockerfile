FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 HOME=/tmp
RUN apt-get update && apt-get install -y --no-install-recommends gcc pkg-config default-libmysqlclient-dev \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --upgrade pip
WORKDIR /app
COPY requirements/ requirements/
# constraints.txt fige les versions exactes (build reproductible, pas de mise à jour surprise).
RUN pip install -r requirements/dev.txt -c requirements/constraints.txt
COPY . .
# Processus applicatif SANS privilèges : une faille d'exécution de code ne donne pas root dans le conteneur.
RUN useradd --system --uid 10001 --no-create-home app
USER 10001
