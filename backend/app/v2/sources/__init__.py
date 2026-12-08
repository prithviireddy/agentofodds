"""External data sources for v2 ingestion (SEC EDGAR and Yahoo Finance). Used only by live ingest and offline tests."""


class SourceError(Exception):
    """A per-company failure from an external source. `status` is a stable machine-readable code."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
