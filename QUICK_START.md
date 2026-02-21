# Quick Start Guide - Tarificador v3 with Improvements

## 🚀 Get Started in 5 Minutes

### Step 1: Install Dependencies

```bash
# Python dependencies
pip install -r requirements.txt

# Frontend dependencies
cd web && npm install && cd ..
```

### Step 2: Setup Logging

```bash
# Create logs directory
mkdir -p logs

# Test logging configuration
python logging_config.py
```

You should see colored log output:
```
2026-02-13 10:00:00 | INFO | Logging configured successfully
```

### Step 3: Configure Environment

Create or update `.env` file:

```bash
# Core Settings
APP_NAME=tarificador
LLM_MODEL=openai/gpt-4o-mini
OPENAI_API_KEY=your_key_here

# Database
EVENT_STORE_DSN=postgresql+psycopg://postgres:postgres@localhost:5432/tarificador
SESSION_STORE_DSN=postgresql+asyncpg://postgres:postgres@localhost:5432/tarificador

# Redis Cache
REDIS_URL=redis://localhost:6379

# Kafka/Redpanda
KAFKA_BOOTSTRAP=localhost:9092

# Observability
OTLP_ENDPOINT=http://localhost:4318
LOG_LEVEL=INFO
```

### Step 4: Start Infrastructure

```bash
# Start PostgreSQL, Redis, Redpanda
docker-compose up -d postgres redis redpanda

# Wait for services to be ready
sleep 5
```

### Step 5: Initialize Database

```bash
# Run migrations (if needed)
python -c "
from apps.shared.event_store import ensure_schema, get_engine
ensure_schema(get_engine())
print('✓ Database initialized')
"
```

### Step 6: Start Application

Open 3 terminals:

**Terminal 1 - API Server:**
```bash
# Add logging to main.py startup
python -c "
from logging_config import setup_logging
import logging
setup_logging(level=logging.INFO, log_file='logs/api.log')
" && uvicorn apps.api.main:app --reload --host 0.0.0.0 --port 8000
```

**Terminal 2 - Quote Worker:**
```bash
python -c "
from logging_config import setup_logging
import logging
setup_logging(level=logging.INFO, log_file='logs/worker.log')

from apps.workers.quote_workers import main
main()
"
```

**Terminal 3 - Frontend:**
```bash
cd web
npm run dev
```

### Step 7: Test the System

Open browser to http://localhost:5173

**Test Conversation:**
```
User: Hola
Bot: Para calcular el riesgo, ¿qué edad tiene el conductor principal?

User: Tengo 35 años, 12 de carnet, CP 28013, 15000 km al año, coche de 3 años, gasolina, 0 siniestros, cliente oro, garaje privado, uso personal, pago anual, matrícula 1234ABC

Bot: ✅ Listo! Tu prima es XXX€/año.
     📋 Opciones: RC Básico, Terceros Ampliado, Todo Riesgo
```

**Verify:**
- ✅ Response time < 1 second
- ✅ No duplicate questions
- ✅ Commercial copy appears
- ✅ All 3 offer options shown

---

## 🧪 Test Specific Improvements

### Test 1: Spanish Tariff Model

```bash
curl -X POST http://localhost:8000/v1/sessions \
  -H "Content-Type: application/json" | jq -r '.session_id' > session.txt

SESSION_ID=$(cat session.txt)

curl -X POST http://localhost:8000/v1/sessions/$SESSION_ID/messages \
  -H "Content-Type: application/json" \
  -d '{
    "text": "driver_age=35, years_license=12, postal_zone=28013, annual_mileage=15000, vehicle_age=3, fuel_type=hibrido, claims_count_last3y=0, loyalty_tier=oro, garage_profile=privado, usage_type=personal, payment_frequency=annual, plate_number=1234ABC"
  }' | jq
```

**Expected:** Quote with Spanish market offers (RC Básico, Terceros Ampliado, Todo Riesgo)

### Test 2: Input Recognition (48 Years)

```bash
# Test age recognition
curl -X POST http://localhost:8000/v1/sessions/$SESSION_ID/messages \
  -H "Content-Type: application/json" \
  -d '{"text": "Tengo 48 años"}' | jq

# Check session state
curl http://localhost:8000/v1/sessions/$SESSION_ID | jq '.state.driver_age'
# Expected: 48
```

### Test 3: Performance Monitoring

```bash
# Check LLM metrics
curl http://localhost:8000/metrics/llm | jq

# Expected output:
{
  "total_calls": 5,
  "total_tokens": 1234,
  "total_cost_usd": 0.0012,
  "avg_latency_ms": 412.5,
  "error_rate": 0.0
}
```

### Test 4: Commercial Payload

```bash
# Get quote ID from previous response
QUOTE_ID="..." # From previous response

# Fetch commercial copy (should be instant)
curl http://localhost:8000/v1/quotes/$QUOTE_ID/commercial_copy | jq

# Expected: Basic copy immediately, enhanced copy after ~2 seconds
```

---

## 📊 Monitoring Dashboard

### Real-time Logs

Watch all logs in real-time:

```bash
# API logs
tail -f logs/api.log

# Worker logs
tail -f logs/worker.log

# Filter for LLM calls
tail -f logs/*.log | grep "llm_call"

# Filter for errors
tail -f logs/*.log | grep "ERROR"
```

### Metrics Endpoints

```bash
# Prometheus metrics (for Grafana)
curl http://localhost:8000/metrics

# LLM metrics (JSON)
curl http://localhost:8000/metrics/llm | jq

# Session state
curl http://localhost:8000/v1/sessions/$SESSION_ID | jq
```

### Performance Benchmarking

```bash
# Install Apache Bench
# brew install httpd (macOS)
# sudo apt-get install apache2-utils (Linux)

# Benchmark quote creation
ab -n 100 -c 10 -p data.json -T application/json \
  http://localhost:8000/v1/sessions/$SESSION_ID/messages

# Check results
# Requests per second should be > 10
# Mean response time should be < 1000ms
```

---

## 🔧 Troubleshooting

### Issue: Models Not Loading

**Error:** `FileNotFoundError: Model artifacts missing`

**Solution:**
```bash
# Train models first
python scripts/train_actuarial_model.py

# Verify models exist
ls -lh data/synth/model/
# Should see: freq_model.joblib, sev_model.joblib
```

### Issue: Commercial Copy Empty

**Check:**
```bash
# 1. Is worker running?
ps aux | grep quote_workers

# 2. Is Kafka running?
docker-compose ps redpanda

# 3. Check worker logs
tail -f logs/worker.log

# 4. Manually trigger worker
python -c "
from apps.workers.quote_workers import handle_quote
from uuid import UUID
import asyncio

quote_id = UUID('your-quote-id-here')
asyncio.run(handle_quote(quote_id))
"
```

### Issue: Duplicate Questions

**Check agent configuration:**
```bash
# Verify Comercial_Intake instruction
grep -A 10 "Comercial_Intake" apps/agents/registry.py

# Should NOT contain "haz pregunta" or "saluda"
```

### Issue: Slow Performance

**Diagnose:**
```bash
# Check model cache
curl http://localhost:8000/metrics/llm | jq '.calls_by_model'

# Check Redis cache hit rate
redis-cli INFO stats | grep keyspace_hits
redis-cli INFO stats | grep keyspace_misses

# Calculate hit rate: hits / (hits + misses)
```

**Fix:**
```bash
# Clear Redis cache if stale
redis-cli FLUSHDB

# Restart API to reload models
# (should only take 1-2 seconds to load)
```

### Issue: High LLM Costs

**Monitor:**
```bash
# Check cost per hour
curl http://localhost:8000/metrics/llm | jq '.total_cost_usd'

# Check which model is most expensive
curl http://localhost:8000/metrics/llm | jq '.calls_by_model'
```

**Optimize:**
```bash
# Switch to cheaper model in .env
LLM_MODEL=openai/gpt-4o-mini  # Cheaper
# instead of
LLM_MODEL=openai/gpt-4o       # More expensive
```

---

## 🎯 Next Steps

### 1. Setup Production Monitoring

**Grafana Dashboard:**
```bash
# Add Prometheus data source
# URL: http://localhost:9090

# Import dashboard
# Use queries from IMPROVEMENTS_SUMMARY.md
```

**Alerts:**
```yaml
# prometheus_alerts.yml
groups:
  - name: tarificador_alerts
    rules:
      - alert: HighLLMLatency
        expr: rate(llm_call_latency_seconds_sum[5m]) / rate(llm_call_latency_seconds_count[5m]) > 2
        annotations:
          summary: "LLM calls are slow (>2s average)"

      - alert: HighErrorRate
        expr: rate(llm_errors_total[5m]) / rate(llm_calls_total[5m]) > 0.05
        annotations:
          summary: "LLM error rate is high (>5%)"
```

### 2. Load Testing

```bash
# Install Locust
pip install locust

# Create load test
cat > locustfile.py << 'EOF'
from locust import HttpUser, task, between

class TarificadorUser(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        # Create session
        response = self.client.post("/v1/sessions")
        self.session_id = response.json()["session_id"]

    @task
    def get_quote(self):
        self.client.post(
            f"/v1/sessions/{self.session_id}/messages",
            json={"text": "Tengo 35 años, 12 de carnet, ..."}
        )
EOF

# Run load test
locust -f locustfile.py --host http://localhost:8000
# Open http://localhost:8089
```

### 3. Setup CI/CD Checks

Add to your CI pipeline:

```yaml
# .github/workflows/quality.yml
- name: Check Performance
  run: |
    python -c "
    from apps.shared.scoring import score_pure_premium
    import time

    start = time.time()
    for _ in range(100):
        score_pure_premium({
            'driver_age': 35,
            'years_license': 12,
            # ... other fields
        })
    duration = time.time() - start

    assert duration < 10, f'Too slow: {duration}s for 100 quotes'
    print(f'✓ Performance OK: {duration:.2f}s for 100 quotes')
    "
```

---

## 📞 Support

**Logs Location:** `logs/`
**Metrics:** http://localhost:8000/metrics/llm
**Health Check:** http://localhost:8000/v1/sessions (should return session_id)

**Common Commands:**
```bash
# Restart everything
docker-compose restart

# View all logs
docker-compose logs -f

# Check service health
docker-compose ps
```

---

**You're all set! 🎉**

The system is now running with:
- ✅ Spanish tariff model
- ✅ Performance optimizations
- ✅ Full observability
- ✅ Fixed input recognition
- ✅ No duplicate questions
- ✅ Working commercial payloads
- ✅ Optimized UI

Start chatting at http://localhost:5173 and monitor at http://localhost:8000/metrics/llm
