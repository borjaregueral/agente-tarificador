import http from "k6/http";
import { check, sleep } from "k6";

export const options = {
  vus: 5,
  duration: "20s"
};

const BASE = __ENV.API_BASE || "http://localhost:8000";

export default function () {
  const sessionRes = http.post(`${BASE}/v1/sessions`, null);
  const sessionId = sessionRes.json("session_id");
  const payload = {
    text:
      "driver_age=40,years_license=20,postal_zone=B,annual_mileage=15000,vehicle_age=8,fuel_type=diesel,claims_count_last3y=1,loyalty_tier=standard,garage_profile=street,usage_type=commute,payment_frequency=monthly,plate_number=5678DEF,dgt_delay_ms=500"
  };
  const res = http.post(`${BASE}/v1/sessions/${sessionId}/messages`, JSON.stringify(payload), {
    headers: { "Content-Type": "application/json" }
  });
  check(res, { "status 200": (r) => r.status === 200 });
  sleep(1);
}
