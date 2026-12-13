# KiCad 9 with SKiDL: renders and checks the adapter design (hw/Makefile).
FROM kicad/kicad:9.0 AS kicad
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3-venv python3-pip make \
    && rm -rf /var/lib/apt/lists/*
ENV KICAD_CONFIG_HOME=/opt/kicad-config
RUN mkdir -p $KICAD_CONFIG_HOME/9.0 \
    && cp /usr/share/kicad/template/sym-lib-table /usr/share/kicad/template/fp-lib-table \
        $KICAD_CONFIG_HOME/9.0/ \
    && chmod -R a+rwX $KICAD_CONFIG_HOME

FROM kicad AS skidl
COPY requirements.txt /tmp/requirements.txt
RUN python3 -m venv --system-site-packages /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt
ENV PATH=/opt/venv/bin:$PATH \
    KICAD_SYMBOL_DIR=/usr/share/kicad/symbols \
    KICAD9_SYMBOL_DIR=/usr/share/kicad/symbols \
    KICAD9_FOOTPRINT_DIR=/usr/share/kicad/footprints \
    KICAD_FOOTPRINT_DIR=/usr/share/kicad/footprints \
    HOME=/tmp \
    PYTHONHASHSEED=0
USER kicad
WORKDIR /work/hw
