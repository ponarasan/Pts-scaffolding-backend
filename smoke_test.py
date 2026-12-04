"""End-to-end smoke test for the Ponnusamy & Co. API.

Run this against a disposable, empty database (no users). See README.md for
the two-terminal setup. The test creates an admin account, business records
and transactions, so never point it at production data.
"""

import json
import uuid
import urllib.error
import urllib.request
from datetime import date, timedelta

BASE = "http://127.0.0.1:8000"


def request(method, path, data=None, token=None, expected=None):
    body = None
    headers = {"Accept": "application/json"}
    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(BASE + path, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as response:
            payload = response.read().decode()
            result = json.loads(payload) if payload else None
            if expected and response.status != expected:
                raise AssertionError(f"{method} {path}: {response.status} != {expected}")
            return result
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode()
        if expected and exc.code == expected:
            return json.loads(detail) if detail else None
        raise AssertionError(f"{method} {path} failed {exc.code}: {detail}")


health = request("GET", "/health")
assert health["status"] == "ok"
status_info = request("GET", "/auth/setup-status")
assert status_info["setup_required"] is True

setup = request(
    "POST",
    "/auth/setup",
    {
        "full_name": "Smoke Test Admin",
        "email": "smoke-admin@example.com",
        "password": "StrongPass123!",
        "expected": None,
    },
)
token = setup["access_token"]

customer = request(
    "POST",
    "/customers",
    {
        "name": "Test Contractor",
        "company_name": "Test Builders",
        "phone": "9876543210",
        "email": "builder@example.com",
        "gst_number": "33ABCDE1234F1Z5",
        "address": "Chennai",
    },
    token,
)
site = request(
    "POST",
    "/sites",
    {
        "customer_id": customer["id"],
        "name": "Test Site",
        "address": "Site Address, Chennai",
        "contact_person": "Supervisor",
        "phone": "9999999999",
    },
    token,
)
h_frame = request(
    "POST",
    "/products",
    {
        "product_code": "HFR-001",
        "name": "H Frame",
        "category": "Frames",
        "description": "Main H frame",
        "unit": "Pieces",
        "total_quantity": 100,
        "rental_rate": 10,
    },
    token,
)
props = request(
    "POST",
    "/products",
    {
        "product_code": "PROP-001",
        "name": "Adjustable Props",
        "category": "Props",
        "description": "Adjustable steel prop",
        "unit": "Pieces",
        "total_quantity": 50,
        "rental_rate": 5,
    },
    token,
)
assert h_frame["available_quantity"] == 100

today = date.today()
order = request(
    "POST",
    "/rentals",
    {
        "customer_id": customer["id"],
        "site_id": site["id"],
        "start_date": today.isoformat(),
        "expected_return_date": (today + timedelta(days=5)).isoformat(),
        "billing_cycle": "Daily",
        "total_square_feet": 100,
        "rate_per_sqft": 7,
        "security_deposit": 1000,
        "advance_payment": 200,
        "advance_method": "Cash",
        "notes": "Smoke workflow",
        "items": [
            {"product_id": h_frame["id"], "quantity": 20, "rental_rate": 10},
            {"product_id": props["id"], "quantity": 10, "rental_rate": 5},
        ],
    },
    token,
)
assert order["status"] == "Pending"
assert order["rent_paid"] == 200
assert order["estimated_amount"] == 700.0
assert order["billing_cycle"] == "Monthly"
order_id = order["id"]

# Cannot dispatch a pending order.
request(
    "POST",
    "/dispatches",
    {
        "rental_order_id": order_id,
        "dispatch_date": today.isoformat(),
        "vehicle_number": "TN01AB1234",
        "driver_name": "Driver",
        "idempotency_key": str(uuid.uuid4()),
        "items": [{"product_id": h_frame["id"], "quantity": 1}],
    },
    token,
    expected=400,
)

server_order = request("PUT", f"/rentals/{order_id}/status", {"status": "Confirmed"}, token)
assert server_order["status"] == "Confirmed"

# Over-dispatch should fail and deduct nothing.
request(
    "POST",
    "/dispatches",
    {
        "rental_order_id": order_id,
        "dispatch_date": today.isoformat(),
        "vehicle_number": "TN01AB1234",
        "driver_name": "Driver",
        "idempotency_key": str(uuid.uuid4()),
        "items": [{"product_id": h_frame["id"], "quantity": 999}],
    },
    token,
    expected=400,
)
assert request("GET", f"/products/{h_frame['id']}", token=token)["available_quantity"] == 100

dispatch_key = str(uuid.uuid4())
dispatch_payload = {
    "rental_order_id": order_id,
    "dispatch_date": today.isoformat(),
    "vehicle_number": "TN01AB1234",
    "driver_name": "Ravi",
    "delivery_notes": "Delivered to gate 2",
    "idempotency_key": dispatch_key,
    "items": [
        {"product_id": h_frame["id"], "quantity": 15},
        {"product_id": props["id"], "quantity": 10},
    ],
}
dispatch = request("POST", "/dispatches", dispatch_payload, token)
assert dispatch["total_quantity"] == 25
retry = request("POST", "/dispatches", dispatch_payload, token)
assert retry["id"] == dispatch["id"]
dispatches = request("GET", f"/dispatches?rental_order_id={order_id}", token=token)
assert len(dispatches) == 1
h_after_dispatch = request("GET", f"/products/{h_frame['id']}", token=token)
assert h_after_dispatch["available_quantity"] == 85
assert h_after_dispatch["rented_quantity"] == 15
order_after_dispatch = request("GET", f"/rentals/{order_id}", token=token)
assert order_after_dispatch["status"] == "Dispatched"

return_key = str(uuid.uuid4())
return_payload = {
    "rental_order_id": order_id,
    "return_date": today.isoformat(),
    "notes": "First partial return",
    "idempotency_key": return_key,
    "items": [
        {
            "product_id": h_frame["id"],
            "good_quantity": 5,
            "damaged_quantity": 2,
            "missing_quantity": 1,
        },
        {
            "product_id": props["id"],
            "good_quantity": 10,
            "damaged_quantity": 0,
            "missing_quantity": 0,
        },
    ],
}
return_record = request("POST", "/returns", return_payload, token)
assert return_record["total_quantity"] == 18
request("POST", "/returns", return_payload, token)
assert len(request("GET", f"/returns?rental_order_id={order_id}", token=token)) == 1

h_after_return = request("GET", f"/products/{h_frame['id']}", token=token)
assert h_after_return["available_quantity"] == 90
assert h_after_return["rented_quantity"] == 7
assert h_after_return["damaged_quantity"] == 2
assert h_after_return["missing_quantity"] == 1
order_after_return = request("GET", f"/rentals/{order_id}", token=token)
assert order_after_return["status"] == "Partially Returned"

payment = request(
    "POST",
    "/payments",
    {
        "rental_order_id": order_id,
        "amount": 300,
        "payment_type": "Rental",
        "payment_method": "UPI",
        "payment_date": today.isoformat(),
        "reference_number": "UPI-1234",
    },
    token,
)
deposit = request(
    "POST",
    "/payments",
    {
        "rental_order_id": order_id,
        "amount": 1000,
        "payment_type": "Security Deposit",
        "payment_method": "Cash",
        "payment_date": today.isoformat(),
    },
    token,
)
receipt = request("GET", f"/payments/{payment['id']}/receipt", token=token)
assert receipt["amount"] == 300.0
assert "Three Hundred" in receipt["amount_in_words"]

invoice = request(
    "POST",
    "/invoices",
    {"rental_order_id": order_id, "invoice_date": today.isoformat()},
    token,
)
assert invoice["line_items"]
assert invoice["line_items"][0]["quantity"] == 100.0
assert invoice["line_items"][0]["quantity_unit"] == "sq ft"
assert invoice["rental_amount"] == 700.0
assert invoice["payment_status"] == "Partially Paid"

# Dispatch the remaining units and finish the order.
dispatch2 = request(
    "POST",
    "/dispatches",
    {
        "rental_order_id": order_id,
        "dispatch_date": today.isoformat(),
        "vehicle_number": "TN02CD5678",
        "driver_name": "Suresh",
        "idempotency_key": str(uuid.uuid4()),
        "items": [{"product_id": h_frame["id"], "quantity": 5}],
    },
    token,
)
final_return = request(
    "POST",
    "/returns",
    {
        "rental_order_id": order_id,
        "return_date": today.isoformat(),
        "notes": "Close order",
        "idempotency_key": str(uuid.uuid4()),
        "items": [{"product_id": h_frame["id"], "good_quantity": 12}],
    },
    token,
)
final_order = request("GET", f"/rentals/{order_id}", token=token)
assert final_order["status"] == "Completed", final_order["status"]
assert final_order["items"][0]["outstanding_quantity"] == 0
assert request("GET", f"/products/{h_frame['id']}", token=token)["available_quantity"] == 97
request("DELETE", f"/rentals/{order_id}", token=token, expected=409)

refreshed = request(
    "PUT", f"/invoices/{invoice['id']}/refresh", {"invoice_date": today.isoformat()}, token
)
assert refreshed["rental_amount"] == 700.0

dashboard = request("GET", "/dashboard", token=token)
assert dashboard["metrics"]["total_materials"] == 150
assert dashboard["metrics"]["active_rentals"] == 0
assert "monthly_revenue" in dashboard

reports = request("GET", "/reports", token=token)
assert reports["rental_history"]
assert reports["customer_outstanding"]
movements = request("GET", "/inventory/movements", token=token)
assert len(movements) >= 10

history = request("GET", f"/customers/{customer['id']}/history", token=token)
assert history["totals"]["total_orders"] == 1
print("SMOKE TEST PASSED")
