# KiCad 10 with SKiDL and Freerouting: builds, routes, checks and renders the
# adapter (hw/Makefile).
# The adapter uses KiCad 9 pad numbers and footprint geometry.
ARG ADAPTER_LIBRARIES=kicad/kicad:9.0
FROM ${ADAPTER_LIBRARIES} AS libraries

FROM kicad/kicad:10.0 AS kicad
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3-venv python3-pip make curl zip \
    && rm -rf /var/lib/apt/lists/*
COPY --from=libraries /usr/share/kicad/symbols /opt/kicad9/symbols
COPY --from=libraries /usr/share/kicad/footprints /opt/kicad9/footprints
COPY --from=libraries /usr/share/kicad/template /opt/kicad9/template
ENV KICAD_CONFIG_HOME=/opt/kicad-config
RUN mkdir -p $KICAD_CONFIG_HOME/10.0 \
    && cp /opt/kicad9/template/sym-lib-table /opt/kicad9/template/fp-lib-table \
        $KICAD_CONFIG_HOME/10.0/ \
    && chmod -R a+rwX $KICAD_CONFIG_HOME

# The 3D models the board's footprints use, for renders.
FROM kicad AS models
ARG PACKAGES3D=9.0.9
COPY models.txt /tmp/models.txt
RUN set -e; mkdir -p /opt/3dmodels && cd /opt/3dmodels \
    && while read -r sum path; do \
        mkdir -p "$(dirname "$path")"; \
        curl -fsSL --retry 5 --retry-all-errors -o "$path" \
            "https://gitlab.com/kicad/libraries/kicad-packages3D/-/raw/$PACKAGES3D/$path"; \
        echo "$sum  $path" | sha256sum -c -; \
    done < /tmp/models.txt

FROM eclipse-temurin:25-jre AS jre

FROM kicad AS skidl
COPY requirements.txt /tmp/requirements.txt
RUN python3 -m venv --system-site-packages /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt

FROM skidl AS hw
ARG FREEROUTING=2.6.0
COPY --from=jre /opt/java/openjdk /opt/java/openjdk
COPY --from=models /opt/3dmodels /opt/3dmodels
ADD --checksum=sha256:a2929fe37767a71d119f52ac99a1615a9aa2b0538742fa514ddafd72a7785729 \
    https://github.com/freerouting/freerouting/releases/download/v${FREEROUTING}/freerouting-${FREEROUTING}.jar \
    /opt/freerouting/freerouting.jar
RUN chmod a+r /opt/freerouting/freerouting.jar
ENV PATH=/opt/venv/bin:/opt/java/openjdk/bin:$PATH \
    JAVA_HOME=/opt/java/openjdk \
    FREEROUTING_JAR=/opt/freerouting/freerouting.jar \
    KICAD_SYMBOL_DIR=/opt/kicad9/symbols \
    KICAD9_SYMBOL_DIR=/opt/kicad9/symbols \
    KICAD9_FOOTPRINT_DIR=/opt/kicad9/footprints \
    KICAD_FOOTPRINT_DIR=/opt/kicad9/footprints \
    KICAD9_3DMODEL_DIR=/opt/3dmodels \
    KICAD10_3DMODEL_DIR=/opt/3dmodels \
    HOME=/tmp \
    PYTHONHASHSEED=0
USER kicad
WORKDIR /work/hw
