FROM golang:1.26-alpine AS builder

WORKDIR /app

COPY go.mod ./
COPY go.sum* ./

RUN go mod download

COPY . .

RUN CGO_ENABLED=0 GOOS=linux go build -o /whatsapp-gateway .

FROM alpine:3.20

RUN apk add --no-cache ca-certificates tzdata

WORKDIR /app
COPY --from=builder /whatsapp-gateway /app/whatsapp-gateway

RUN mkdir -p /app/data && chmod 755 /app/data

EXPOSE 8085
ENV PORT=8085
ENV DB_DIALECT=postgres

CMD ["/app/whatsapp-gateway"]
