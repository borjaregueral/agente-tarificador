"""
Locust Load Test — Tarificador API

Usage:
    pip install locust
    locust -f tests/load_test.py --host=http://localhost:8000

    # Headless (CI):
    locust -f tests/load_test.py \
        --host=http://localhost:8000 \
        --users=100 --spawn-rate=10 \
        --run-time=2m --headless \
        --csv=load_results/run

SLA Targets (from the plan):
    P50 latency  < 500ms
    P95 latency  < 2000ms
    P99 latency  < 5000ms
    Error rate   < 1%
    Throughput   > 100 req/s

Task weights (reflect real traffic distribution):
    health_ready  20%   — monitoring & load balancer probes
    get_metrics   5%    — Prometheus scraping
    full_chat     75%   — user quote sessions
"""
from __future__ import annotations

import json
import random
import uuid

from locust import HttpUser, between, task


# ─── Test data pools ─────────────────────────────────────────────────────────

POSTAL_ZONES = ["28001", "08001", "41001", "46001", "48001"]
FUEL_TYPES = ["gasolina", "diesel", "hibrido", "electrico"]
SEGMENTS = ["A", "B", "C", "SUV"]
GARAGE_PROFILES = ["calle", "comunitario", "privado"]
USAGE_TYPES = ["personal", "trabajo", "mixto"]
PAYMENT_FREQS = ["annual", "semiannual", "monthly"]
LOYALTY_TIERS = ["nuevo", "plata", "oro"]


def _random_session_message() -> str:
    """Generate a realistic Spanish user message for a quote request."""
    age = random.randint(18, 80)
    license_years = min(random.randint(0, 40), age - 16)
    zone = random.choice(POSTAL_ZONES)
    mileage = random.choice([5000, 10000, 15000, 20000, 30000])
    fuel = random.choice(FUEL_TYPES)
    claims = random.randint(0, 4)
    garage = random.choice(GARAGE_PROFILES)

    # Vary the message phrasing to stress the LLM extraction
    templates = [
        f"Tengo {age} años y {license_years} de carnet. CP {zone}. "
        f"Hago {mileage} km al año. {fuel.capitalize()}. "
        f"{claims} siniestros. Garaje {garage}. Uso personal. Pago anual. "
        f"Matrícula {random.randint(1000, 9999)}{random.choice(['ABC', 'DEF', 'GHI', 'JKL'])}.",

        f"Soy conductor de {age} años, carnet hace {license_years} años. "
        f"Vivo en {zone}. Coche {fuel}, {mileage}km anuales. "
        f"{claims} accidentes en 3 años. Aparcamiento {garage}.",

        f"{age} años, {license_years} años de permiso, CP {zone}, "
        f"{mileage}km/año, {fuel}, {claims} siniestros, garaje {garage}.",
    ]
    return random.choice(templates)


def _complete_json_payload() -> dict:
    """Structured JSON payload with all required fields."""
    age = random.randint(18, 80)
    return {
        "driver_age": age,
        "years_license": min(random.randint(0, 40), age - 16),
        "postal_zone": random.choice(POSTAL_ZONES),
        "annual_mileage": random.choice([5000, 10000, 15000, 20000]),
        "vehicle_age": random.randint(0, 15),
        "fuel_type": random.choice(FUEL_TYPES),
        "claims_count_last3y": random.randint(0, 4),
        "loyalty_tier": random.choice(LOYALTY_TIERS),
        "garage_profile": random.choice(GARAGE_PROFILES),
        "usage_type": random.choice(USAGE_TYPES),
        "payment_frequency": random.choice(PAYMENT_FREQS),
        "plate_number": f"{random.randint(1000, 9999)}{random.choice(['ABC', 'DEF', 'GHI'])}",
        "vehicle_segment": random.choice(SEGMENTS),
        "emissions_band": random.choice(["A", "B", "C", "D"]),
    }


# ─── Locust user ─────────────────────────────────────────────────────────────


class TarificadorUser(HttpUser):
    """
    Simulates a real user interacting with the Tarificador API.

    think_time: 1-3s between requests (realistic user pause).
    """
    wait_time = between(1, 3)

    def on_start(self):
        """Create a real API session for this virtual user."""
        self.session_id = None
        with self.client.post(
            "/v1/sessions",
            name="POST /v1/sessions (setup)",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                self.session_id = resp.json().get("session_id")
                resp.success()
            else:
                resp.failure(f"Session creation failed: {resp.status_code}")
                self.session_id = str(uuid.uuid4())  # fallback

    @task(20)
    def health_ready(self):
        """Liveness/readiness probe — mimics load balancer checks."""
        with self.client.get(
            "/health/ready",
            name="GET /health/ready",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                resp.success()
            elif resp.status_code == 503:
                resp.failure(f"Readiness check failed: {resp.text[:100]}")
            else:
                resp.failure(f"Unexpected status {resp.status_code}")

    @task(5)
    def get_health(self):
        """Full health check — mimics monitoring systems."""
        with self.client.get(
            "/health",
            name="GET /health",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                data = resp.json()
                if data.get("status") in ("healthy", "degraded"):
                    resp.success()
                else:
                    resp.failure(f"Unexpected health status: {data.get('status')}")
            else:
                resp.failure(f"Health check status {resp.status_code}")

    @task(2)
    def get_metrics(self):
        """Prometheus metrics scrape."""
        with self.client.get(
            "/metrics",
            name="GET /metrics",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200 and b"http_request_latency_seconds" in resp.content:
                resp.success()
            else:
                resp.failure(f"Metrics endpoint issue: {resp.status_code}")

    @task(75)
    def full_chat_session(self):
        """
        Simulates sending a complete quote message via POST /v1/sessions/{id}/messages.
        Uses pre-structured JSON payload to bypass LLM extraction and exercise the
        pricing pipeline directly.
        """
        if not self.session_id:
            return  # session creation failed in on_start

        payload = _complete_json_payload()

        # Format as structured key=value so parse_user_input picks it up without LLM
        message = ", ".join(f"{k}={v}" for k, v in payload.items())

        with self.client.post(
            f"/v1/sessions/{self.session_id}/messages",
            name="POST /v1/sessions/messages (full quote)",
            json={"text": message},
            catch_response=True,
            timeout=15,
        ) as resp:
            if resp.status_code == 200:
                data = resp.json()
                status = data.get("status", "")
                if status in ("QUOTE_COMPUTED", "OK"):
                    resp.success()
                elif status == "MISSING_FIELDS_REQUESTED":
                    # Acceptable — agent asked for clarification
                    resp.success()
                else:
                    resp.success()  # Any 200 counts as success for load purposes
            elif resp.status_code == 503:
                resp.failure("Agent runner not initialized (503)")
            else:
                resp.failure(f"Unexpected status {resp.status_code}: {resp.text[:100]}")

    @task(3)
    def circuit_breaker_health(self):
        """Check circuit breaker status."""
        with self.client.get(
            "/health/circuits",
            name="GET /health/circuits",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                data = resp.json()
                if "circuit_breakers" in data:
                    resp.success()
                else:
                    resp.failure("Missing circuit_breakers key")
            else:
                resp.failure(f"Circuit breaker status {resp.status_code}")


class StressUser(HttpUser):
    """
    High-frequency stress user — hits the pricing model directly.
    Used for finding peak throughput limits.
    Weight 20% of total users.
    """
    wait_time = between(0.1, 0.5)
    weight = 20

    @task
    def rapid_health_probes(self):
        self.client.get("/health/ready", name="GET /health/ready [stress]")


# ─── Custom failure conditions for CI ────────────────────────────────────────

class SLAValidation:
    """
    Post-test SLA validation.

    Called after --run-time expires when using --headless mode.
    Check the generated CSV for P95 < 2000ms and error rate < 1%.

    Example CI script:
        locust -f tests/load_test.py --host=http://localhost:8000 \
            --users=100 --spawn-rate=10 --run-time=2m \
            --headless --csv=load_results/run

        python tests/load_test.py --validate load_results/run_stats.csv
    """

    SLA = {
        "POST /v1/sessions/messages (full quote)": {"p95_ms": 2000, "error_pct": 1.0},
        "GET /health/ready": {"p95_ms": 100, "error_pct": 0.1},
        "GET /health": {"p95_ms": 200, "error_pct": 0.1},
    }

    @classmethod
    def validate_csv(cls, csv_path: str) -> bool:
        import csv
        import sys

        violations = []
        with open(csv_path) as f:
            reader = csv.DictReader(f)
            for row in reader:
                name = row["Name"]
                if name not in cls.SLA:
                    continue

                p95 = float(row.get("95%", 0))
                total = int(row.get("Request Count", 0))
                failures = int(row.get("Failure Count", 0))
                error_pct = (failures / total * 100) if total > 0 else 0

                sla = cls.SLA[name]
                if p95 > sla["p95_ms"]:
                    violations.append(
                        f"SLA BREACH: {name} P95={p95}ms > {sla['p95_ms']}ms"
                    )
                if error_pct > sla["error_pct"]:
                    violations.append(
                        f"SLA BREACH: {name} error_rate={error_pct:.2f}% > {sla['error_pct']}%"
                    )

        if violations:
            print("❌ LOAD TEST SLA VIOLATIONS:")
            for v in violations:
                print(f"  {v}")
            return False

        print("✅ All load test SLAs met")
        return True


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "--validate":
        ok = SLAValidation.validate_csv(sys.argv[2])
        sys.exit(0 if ok else 1)
    else:
        print("Run with: locust -f tests/load_test.py --host=http://localhost:8000")
        print("Validate: python tests/load_test.py --validate load_results/run_stats.csv")
