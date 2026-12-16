FROM ghcr.io/immich-app/immich-server:v3.2.4@sha256:d317916b28090c33eb36b308464ea391f8b7df1d850fcfea227a39ec879718c2
RUN apt-get update && apt-get install -y --no-install-recommends python3-venv \
    && rm -rf /var/lib/apt/lists/*
COPY smb-prototype/requirements.txt /opt/immich-smb/requirements.txt
RUN python3 -m venv /opt/immich-smb/venv \
    && /opt/immich-smb/venv/bin/pip install --no-cache-dir -r /opt/immich-smb/requirements.txt
ENV PATH="/opt/immich-smb/venv/bin:$PATH"
COPY smb-prototype/smb-original-store.mjs smb-prototype/smb_media.py /opt/immich-smb/
COPY dist/middleware/file-upload.interceptor.js /usr/src/app/server/dist/middleware/
COPY dist/repositories/storage.repository.js /usr/src/app/server/dist/repositories/
COPY dist/services/asset-media.service.js /usr/src/app/server/dist/services/
COPY dist/utils/file.js dist/utils/smb-originals.js /usr/src/app/server/dist/utils/
