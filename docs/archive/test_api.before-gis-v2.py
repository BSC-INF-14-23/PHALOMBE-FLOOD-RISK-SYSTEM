
import json
import urllib.request
import urllib.error
import sys


# ==========================================
# API TEST CONFIGURATION
# ==========================================

BASE_URL = "http://127.0.0.1:5000"

API_TESTS = [
    {
        "name": "Health Check",
        "endpoint": "/api/health",
        "expected_type": "health"
    },
    {
        "name": "Settlements",
        "endpoint": "/api/settlements",
        "expected_type": "collection",
        "expected_count": 4
    },
    {
        "name": "Flood Zones",
        "endpoint": "/api/flood-zones",
        "expected_type": "collection",
        "expected_count": 3
    },
    {
        "name": "Evacuation Centres",
        "endpoint": "/api/evacuation-centres",
        "expected_type": "collection",
        "expected_count": 3
    },
    {
        "name": "Nearest Centres",
        "endpoint": "/api/nearest-centres",
        "expected_type": "collection",
        "expected_count": 4
    },
    {
        "name": "Accessibility",
        "endpoint": "/api/accessibility",
        "expected_type": "collection",
        "expected_count": 4
    },
    {
        "name": "Centre Assessments",
        "endpoint": "/api/centre-assessments",
        "expected_type": "collection",
        "expected_count": 3
    },
    {
        "name": "Dashboard Summary",
        "endpoint": "/api/dashboard/summary",
        "expected_type": "dashboard"
    }
]


# ==========================================
# TEST EXECUTION
# ==========================================

def test_endpoint(api_test):

    endpoint = api_test["endpoint"]
    url = BASE_URL + endpoint
    expected_type = api_test["expected_type"]

    try:

        # Send HTTP GET request
        request = urllib.request.Request(
            url,
            method="GET",
            headers={"Accept": "application/json"}
        )

        with urllib.request.urlopen(
            request,
            timeout=10
        ) as response:

            # Check HTTP status code
            if response.status != 200:
                raise AssertionError(
                    f"Expected HTTP 200, got {response.status}"
                )

            # Read response body
            response_body = response.read().decode("utf-8")

        # Check whether response contains valid JSON
        try:
            result = json.loads(response_body)

        except json.JSONDecodeError:
            raise AssertionError(
                "Response is not valid JSON"
            )

        # Check response is a JSON object
        if not isinstance(result, dict):
            raise AssertionError(
                "Expected a JSON object"
            )

        # ----------------------------------
        # HEALTH API VALIDATION
        # ----------------------------------

        if expected_type == "health":

            if result.get("status") != "healthy":
                raise AssertionError(
                    "Health check did not return healthy"
                )

        # ----------------------------------
        # OTHER API STATUS VALIDATION
        # ----------------------------------

        else:

            if result.get("status") != "success":
                raise AssertionError(
                    "API did not return status: success"
                )

        # ----------------------------------
        # COLLECTION API VALIDATION
        # ----------------------------------

        if expected_type == "collection":

            data = result.get("data")

            if not isinstance(data, list):
                raise AssertionError(
                    "Expected data to be a list"
                )

            actual_count = result.get("count")
            expected_count = api_test["expected_count"]

            if actual_count != expected_count:
                raise AssertionError(
                    f"Expected {expected_count} records, "
                    f"received {actual_count}"
                )

            if len(data) != expected_count:
                raise AssertionError(
                    f"Expected {expected_count} data records, "
                    f"received {len(data)}"
                )

        # ----------------------------------
        # DASHBOARD API VALIDATION
        # ----------------------------------

        elif expected_type == "dashboard":

            summary = result.get("summary")

            risk_breakdown = result.get(
                "settlement_risk_breakdown"
            )

            if not isinstance(summary, dict):
                raise AssertionError(
                    "Dashboard summary is missing or invalid"
                )

            if not isinstance(risk_breakdown, dict):
                raise AssertionError(
                    "Settlement risk breakdown is missing or invalid"
                )

            required_fields = [
                "total_settlements",
                "settlements_with_recorded_flood_zone_exposure",
                "total_potential_evacuation_centres",
                "centres_requiring_verification"
            ]

            for field in required_fields:

                if field not in summary:
                    raise AssertionError(
                        f"Missing dashboard field: {field}"
                    )

                if (
                    not isinstance(summary[field], int)
                    or isinstance(summary[field], bool)
                ):
                    raise AssertionError(
                        f"Dashboard field {field} is not an integer"
                    )

        return True, "HTTP 200 | Valid JSON | Data checks passed"

    except urllib.error.HTTPError as error:

        return False, f"HTTP {error.code}: {error.reason}"

    except urllib.error.URLError as error:

        return False, f"Connection failed: {error.reason}"

    except Exception as error:

        return False, str(error)


# ==========================================
# MAIN TEST REPORT
# ==========================================

def run_tests():

    passed = 0
    failed = 0

    print("\n==========================================")
    print("       PHALOMBE API TEST REPORT")
    print("==========================================\n")

    for api_test in API_TESTS:

        success, message = test_endpoint(api_test)

        endpoint = api_test["endpoint"]

        if success:

            passed += 1

            print(f"[PASS] GET {endpoint}")
            print(f"       {message}")

        else:

            failed += 1

            print(f"[FAIL] GET {endpoint}")
            print(f"       {message}")

        print()

    total = passed + failed

    print("==========================================")
    print("              TEST SUMMARY")
    print("==========================================")

    print(f"TOTAL:  {total}")
    print(f"PASSED: {passed}")
    print(f"FAILED: {failed}")

    print("==========================================")

    if failed == 0:

        print("ALL API TESTS PASSED!")

    else:

        print("SOME API TESTS FAILED.")

    print("==========================================\n")

    if failed > 0:
        sys.exit(1)


# ==========================================
# RUN TESTS
# ==========================================

if __name__ == "__main__":

    run_tests()
