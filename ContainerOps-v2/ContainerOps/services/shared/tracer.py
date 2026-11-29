"""
OpenTelemetry distributed tracing setup for FastAPI microservices.

Why BatchSpanProcessor instead of SimpleSpanProcessor?
SimpleSpanProcessor blocks every HTTP request while synchronously exporting each span,
degrading tail latency (p99) under load. BatchSpanProcessor buffers spans in memory and
exports asynchronously in batches (max_export_batch_size=512, schedule_delay_millis=2000),
protecting request latency while keeping telemetry overhead negligible.
"""

import os
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource, SERVICE_NAME, SERVICE_VERSION
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor


def setup_tracing(app, service_name: str, service_version: str = "1.0.0"):
    resource = Resource.create(
        {
            SERVICE_NAME: service_name,
            SERVICE_VERSION: service_version,
            "deployment.environment": os.getenv("ENVIRONMENT", "minikube"),
            "k8s.pod.name": os.getenv("POD_NAME", os.getenv("HOSTNAME", "local")),
            "k8s.namespace.name": os.getenv("POD_NAMESPACE", "containerops"),
        }
    )

    provider = TracerProvider(resource=resource)
    otlp_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()

    if otlp_endpoint:
        exporter = OTLPSpanExporter(endpoint=otlp_endpoint, insecure=True)
        provider.add_span_processor(
            BatchSpanProcessor(
                exporter,
                max_queue_size=2048,
                schedule_delay_millis=2000,
                max_export_batch_size=512,
                export_timeout_millis=10000,
            )
        )
    elif os.getenv("OTEL_CONSOLE_EXPORT", "false").lower() == "true":
        provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))

    trace.set_tracer_provider(provider)

    # Auto-instrument incoming FastAPI requests and outgoing HTTPX calls
    # Exclude /metrics and health probes so telemetry noise stays low
    FastAPIInstrumentor.instrument_app(
        app,
        excluded_urls="/metrics,/healthz,/readyz",
    )
    HTTPXClientInstrumentor().instrument()
    return trace.get_tracer(service_name)
