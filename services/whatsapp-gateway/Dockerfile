# Build stage
FROM golang:1.23-alpine AS builder

# Instalar dependências para compilação CGO (SQLite)
RUN apk add --no-cache gcc musl-dev git

WORKDIR /app

COPY go.mod ./
# Se houver go.sum copia, senão baixa dependências
COPY go.sum* ./
RUN go mod download || true

COPY . .

# Compila o binário otimizado
RUN CGO_ENABLED=1 GOOS=linux go build -ldflags="-s -w" -o /whatsapp-gateway main.go

# Runtime stage minimalista
FROM alpine:3.20

RUN apk add --no-cache ca-certificates tzdata sqlite-libs

WORKDIR /app

COPY --from=builder /whatsapp-gateway /app/whatsapp-gateway

EXPOSE 8085

ENV PORT=8085 \
    DB_DIALECT=sqlite3 \
    DB_URI="file:/app/data/sessions.db?_foreign_keys=on"

VOLUME ["/app/data"]

ENTRYPOINT ["/app/whatsapp-gateway"]
