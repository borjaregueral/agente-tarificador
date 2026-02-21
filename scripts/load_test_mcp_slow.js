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
      "driver_age=29,years_license=8,postal_zone=C,annual_mileage=20000,vehicle_age=3,fuel_type=hybrid,claims_count_last3y=0,loyalty_tier=silver,garage_profile=private,usage_type=personal,payment_frequency=semiannual,plate_number=9101GHI,mcp_delay_ms=500"
  };
  const res = http.post(`${BASE}/v1/sessions/${sessionId}/messages`, JSON.stringify(payload), {
    headers: { "Content-Type": "application/json" }
  });
  check(res, { "status 200": (r) => r.status === 200 });
  sleep(1);
}
