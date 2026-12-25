FROM node:22-alpine AS frontend
WORKDIR /src/frontend
COPY frontend/package*.json frontend/.npmrc ./
RUN npm ci --legacy-peer-deps
COPY frontend/ ./
RUN npm run build

FROM golang:1.24-alpine AS backend
WORKDIR /src
COPY go.mod ./
COPY main.go ./
COPY internal/ ./internal/
COPY --from=frontend /src/frontend/build ./frontend/build
RUN go mod tidy && CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /pteroupnp .

FROM gcr.io/distroless/static-debian12
COPY --from=backend /pteroupnp /pteroupnp

ENV DB_PATH=/data/pteroupnp.db
ENV PORT=8180
VOLUME /data
EXPOSE 8180

ENTRYPOINT ["/pteroupnp"]
