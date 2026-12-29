FROM node:24-bookworm-slim

# Firefox dessine la 3D ; sans carte graphique, Mesa (llvmpipe) calcule l'image sur le processeur.
RUN apt-get update && apt-get install -y --no-install-recommends \
        firefox-esr ffmpeg xvfb libegl1 libgl1 libgl1-mesa-dri libpci3 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund && npm cache clean --force
COPY . .
RUN mkdir -p /cache && chown node:node /cache

ENV LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe DISPLAY=:9
USER node
EXPOSE 8080
# Firefox n'active la 3D qu'avec un écran, même virtuel. Le verrou reste d'un démarrage à l'autre : on l'efface.
CMD ["sh", "-c", "rm -f /tmp/.X9-lock; Xvfb :9 -screen 0 1280x720x24 -nolisten tcp 2>/dev/null & exec node server.mjs"]
