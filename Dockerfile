FROM python:3.12-slim

# git is pawlish's only external tool; everything else is stdlib.
RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /src
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir . && rm -rf /src

WORKDIR /repo
ENTRYPOINT ["pawlish"]
CMD ["--help"]
