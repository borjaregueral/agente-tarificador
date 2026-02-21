import http from "k6/http";
import { check, sleep } from "k6";

export const options = {
  vus: 10,
  duration: "30s"
};

const BASE = __ENV.API_BASE || "http://localhost:8000";

export default function () {
  const sessionRes = http.post(`${BASE}/v1/sessions`, null);
  const sessionId = sessionRes.json("session_id");
  const payload = {
    text:
      "driver_age=34,years_license=12,postal_zone=A,annual_mileage=12000,vehicle_age=5,fuel_type=gasoline,claims_count_last3y=0,loyalty_tier=gold,garage_profile=private,usage_type=personal,payment_frequency=annual,plate_number=1234ABC"
  };
  const res = http.post(`${BASE}/v1/sessions/${sessionId}/messages`, JSON.stringify(payload), {
    headers: { "Content-Type": "application/json" }
  });
  check(res, { "status 200": (r) => r.status === 200 });
  sleep(1);
}
