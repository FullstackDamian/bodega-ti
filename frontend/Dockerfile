# ---- Etapa 1: build ----
FROM node:20-alpine AS builder

WORKDIR /app

# Primero las dependencias, en su propia capa: package.json cambia mucho menos
# que el codigo, asi que un cambio en src/ no obliga a reinstalar node_modules.
COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run build

# ---- Etapa 2: servir ----
FROM nginx:1.27-alpine

# El builder de Angular 19 deja el sitio en dist/<proyecto>/browser, no en
# dist/<proyecto>. Copiar el nivel de arriba serviria un indice que no existe.
COPY --from=builder /app/dist/bodega-ti/browser /usr/share/nginx/html

COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

# nginx en primer plano: si se demoniza, el contenedor arranca y muere al
# instante porque su proceso principal termina.
CMD ["nginx", "-g", "daemon off;"]
