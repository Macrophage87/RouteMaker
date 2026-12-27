# The Calm routes simulation's libraries (scripts/analysis/calm_routes), built on the test box by
# scripts/cloud/sims/calm-routes.sh the first time it runs. Not a service, and nothing of the site
# is in it: the code and the data are mounted when it runs, with no network.
#
# Python 3.12, a version newer than the api's image: these numpy and pandas releases need it.
# To move the base: `docker pull python:3.12-slim-bookworm`, then `docker image inspect -f
# '{{index .RepoDigests 0}}' python:3.12-slim-bookworm`.
FROM docker.io/library/python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2

COPY docker/requirements-calm-routes.txt /tmp/requirements-calm-routes.txt
# Wheels alone and nothing unlisted: no compiler is here, and `pip check` fails the build when a
# pin is missing. osmium's wheel looks for the system's libexpat, which the slim base lacks.
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends libexpat1; \
    rm -rf /var/lib/apt/lists/*; \
    pip install --no-cache-dir --disable-pip-version-check --only-binary :all: --no-deps \
        -r /tmp/requirements-calm-routes.txt; \
    pip check --disable-pip-version-check; \
    python -c "import matplotlib, numpy, osmium, pandas, scipy.sparse.csgraph, shapefile, shapely"

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001:10001
