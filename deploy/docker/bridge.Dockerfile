# syntax=docker/dockerfile:1
ARG GO_VERSION=1.25
FROM golang:${GO_VERSION} AS build
ENV GOTOOLCHAIN=auto CGO_ENABLED=0
WORKDIR /src
COPY bridge/go.mod bridge/go.sum ./
RUN go mod download
COPY bridge/ ./
RUN go build -trimpath -ldflags="-s -w" -o /bridge .

FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /bridge /bridge
USER nonroot:nonroot
EXPOSE 8088
ENTRYPOINT ["/bridge"]
