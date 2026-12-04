import threading
import time
from collections import defaultdict


class MetricsRegistry:
    """Thread-safe Prometheus text-format metrics registry with zero external dependencies."""

    DURATION_BUCKETS = (0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0)

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.http_requests_total: dict[tuple[str, str, str], int] = defaultdict(int)
        self.rag_queries_total: dict[str, int] = defaultdict(int)
        self.in_flight_requests: int = 0
        self.vector_store_entries: int = 0
        self.retrieved_sources_sum: int = 0
        self.retrieved_images_sum: int = 0
        self.http_duration = self._new_histogram()
        self.retrieval_duration = self._new_histogram()
        self.llm_duration = self._new_histogram()

    def _new_histogram(self) -> dict:
        return {
            "buckets": {b: 0 for b in self.DURATION_BUCKETS},
            "count": 0,
            "sum": 0.0,
        }

    def _observe(self, hist: dict, value: float) -> None:
        hist["count"] += 1
        hist["sum"] += max(0.0, float(value))
        for b in self.DURATION_BUCKETS:
            if value <= b:
                hist["buckets"][b] += 1

    def inc_in_flight(self, delta: int) -> None:
        with self._lock:
            self.in_flight_requests = max(0, self.in_flight_requests + delta)

    def record_http(self, method: str, path: str, status: int, duration_s: float) -> None:
        with self._lock:
            self.http_requests_total[(method, path, str(status))] += 1
            self._observe(self.http_duration, duration_s)

    def record_query(
        self,
        status: str,
        retrieval_s: float,
        llm_s: float | None,
        sources_count: int,
        images_count: int,
    ) -> None:
        with self._lock:
            self.rag_queries_total[status] += 1
            self._observe(self.retrieval_duration, retrieval_s)
            if llm_s is not None:
                self._observe(self.llm_duration, llm_s)
            self.retrieved_sources_sum += max(0, sources_count)
            self.retrieved_images_sum += max(0, images_count)

    def set_vector_store_entries(self, count: int) -> None:
        with self._lock:
            self.vector_store_entries = max(0, count)

    def _render_histogram(self, name: str, help_text: str, hist: dict) -> list[str]:
        lines = [f"# HELP {name} {help_text}", f"# TYPE {name} histogram"]
        for b in self.DURATION_BUCKETS:
            lines.append(f'{name}_bucket{{le="{b}"}} {hist["buckets"][b]}')
        lines.append(f'{name}_bucket{{le="+Inf"}} {hist["count"]}')
        lines.append(f"{name}_sum {hist['sum']:.6f}")
        lines.append(f"{name}_count {hist['count']}")
        return lines

    def export_prometheus(self) -> str:
        with self._lock:
            lines: list[str] = [
                "# HELP rag_http_requests_total Total HTTP requests handled by FastAPI",
                "# TYPE rag_http_requests_total counter",
            ]
            for (method, path, status), count in sorted(self.http_requests_total.items()):
                lines.append(
                    f'rag_http_requests_total{{method="{method}",path="{path}",status="{status}"}} {count}'
                )

            lines.extend([
                "# HELP rag_in_flight_requests Number of active HTTP requests",
                "# TYPE rag_in_flight_requests gauge",
                f"rag_in_flight_requests {self.in_flight_requests}",
                "# HELP rag_vector_store_entries Total indexed vectors in FAISS",
                "# TYPE rag_vector_store_entries gauge",
                f"rag_vector_store_entries {self.vector_store_entries}",
                "# HELP rag_queries_total Total RAG queries by outcome",
                "# TYPE rag_queries_total counter",
            ])
            for status, count in sorted(self.rag_queries_total.items()):
                lines.append(f'rag_queries_total{{status="{status}"}} {count}')

            lines.extend([
                "# HELP rag_retrieved_sources_total Cumulative retrieved text chunks",
                "# TYPE rag_retrieved_sources_total counter",
                f"rag_retrieved_sources_total {self.retrieved_sources_sum}",
                "# HELP rag_retrieved_images_total Cumulative CLIP-matched images",
                "# TYPE rag_retrieved_images_total counter",
                f"rag_retrieved_images_total {self.retrieved_images_sum}",
            ])

            lines.extend(self._render_histogram(
                "rag_http_request_duration_seconds",
                "HTTP request latency in seconds",
                self.http_duration,
            ))
            lines.extend(self._render_histogram(
                "rag_retrieval_duration_seconds",
                "FAISS + CLIP retrieval latency in seconds",
                self.retrieval_duration,
            ))
            lines.extend(self._render_histogram(
                "rag_llm_duration_seconds",
                "Groq LLM generation latency in seconds",
                self.llm_duration,
            ))
            return "\n".join(lines) + "\n"


metrics = MetricsRegistry()
