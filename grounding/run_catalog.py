"""Run a frozen local catalog development suite with actual coordinate clicks."""
import argparse
import base64
import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from common import parse_point, hit
from demo_agent import to_viewport

PRODUCTS = [
    ("blue-backpack", "Blue backpack"),
    ("red-backpack", "Red backpack"),
    ("blue-bottle", "Blue water bottle"),
    ("green-bottle", "Green water bottle"),
    ("black-mug", "Black travel mug"),
    ("blue-mug", "Blue travel mug"),
]
REFERENCE = """
const target = document.querySelector('tr[data-product-id="' + arguments[0] + '"] button');
const rect = target.getBoundingClientRect();
const x = rect.x + rect.width / 2, y = rect.y + rect.height / 2;
const top = document.elementFromPoint(x, y);
return {
 bbox: [rect.left / innerWidth, rect.top / innerHeight, rect.right / innerWidth, rect.bottom / innerHeight],
 center: [x / innerWidth * 1000, y / innerHeight * 1000],
 visible: rect.width > 0 && rect.height > 0 && rect.left >= 0 && rect.top >= 0
          && rect.right <= innerWidth && rect.bottom <= innerHeight && top === target,
 viewport: [innerWidth, innerHeight]
};
"""


def request_json(url, payload=None):
    encoded = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(url, data=encoded, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--oracle-check", action="store_true")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)

    from selenium import webdriver
    from selenium.webdriver.common.actions.action_builder import ActionBuilder
    from selenium.webdriver.support.ui import WebDriverWait
    from PIL import Image

    endpoint = f"http://127.0.0.1:{args.port}"
    info = {"mode": "oracle_check"} if args.oracle_check else request_json(endpoint + "/health")
    page = ROOT / "catalog_page.html"
    summary = {
        "model": info,
        "page_sha256": hashlib.sha256(page.read_bytes()).hexdigest(),
        "suite": "catalog-development-v1",
        "split": "development",
        "budget_per_case": 1,
        "note": "One synthetic catalog template; target localization and one-click execution.",
    }
    options = webdriver.EdgeOptions()
    options.add_argument("--headless=new")
    driver = webdriver.Edge(options=options)
    rows = []
    try:
        summary["browser_version"] = driver.capabilities.get("browserVersion")
        for width in (980, 1400):
            driver.set_window_size(width, 800)
            for order in (0, 1):
                for product_id, name in PRODUCTS:
                    case_id = f"w{width}-o{order}-{product_id}"
                    url = page.resolve().as_uri() + f"?order={order}"
                    driver.get(url)
                    WebDriverWait(driver, 10).until(
                        lambda browser: browser.execute_script("return document.querySelectorAll('tbody tr').length") == 6
                    )
                    if driver.current_url != url:
                        raise RuntimeError("Unexpected navigation")
                    reference = driver.execute_script(REFERENCE, product_id)
                    if not reference["visible"]:
                        raise RuntimeError("Target is clipped or occluded")
                    screenshot = args.out / f"{case_id}.png"
                    driver.save_screenshot(str(screenshot))
                    instruction = f'The View button in the row for the product "{name}".'
                    if args.oracle_check:
                        prediction = {"point": reference["center"], "raw": json.dumps(reference["center"])}
                    else:
                        prediction = request_json(endpoint + "/locate", {
                            "instruction": instruction,
                            "image_base64": base64.b64encode(screenshot.read_bytes()).decode(),
                        })
                    point = parse_point(json.dumps(prediction.get("point")))
                    clicked_element = None
                    with Image.open(screenshot) as image:
                        image_size = image.size
                    trace = {
                        "screenshot_size": list(image_size),
                        "viewport_css_size": reference["viewport"],
                        "device_pixel_ratio": driver.execute_script("return devicePixelRatio"),
                        "normalized_point": point,
                    }
                    if point is not None:
                        x, y = to_viewport(point[0], point[1], image_size, reference["viewport"])
                        expected_css = [
                            point[axis] * reference["viewport"][axis] / 1000 for axis in (0, 1)
                        ]
                        rounding_error = [x - expected_css[0], y - expected_css[1]]
                        if max(abs(value) for value in rounding_error) > 1.000001:
                            raise ValueError("Coordinate conversion differs from the normalized contract")
                        trace.update({
                            "screenshot_xy": [point[i] * image_size[i] / 1000 for i in (0, 1)],
                            "css_xy_before_rounding": expected_css,
                            "mouse_xy": [x, y],
                            "rounding_error_css": rounding_error,
                        })
                        clicked_element = driver.execute_script("""
                            const e = document.elementFromPoint(arguments[0], arguments[1]);
                            const row = e && e.closest('tr[data-product-id]');
                            return e ? {tag:e.tagName, text:e.textContent.trim().slice(0,100),
                                        product:row ? row.dataset.productId : null} : null;
                        """, x, y)
                        action = ActionBuilder(driver)
                        action.pointer_action.move_to_location(x, y)
                        action.pointer_action.click()
                        action.perform()
                    state = driver.execute_script("""
                        return {...window.catalogResult,
                                dialogOpen:document.querySelector('#details').open,
                                title:document.querySelector('#detail-title').textContent};
                    """)
                    success = state["openedId"] == product_id and state["dialogOpen"] and state["title"] == name
                    if success:
                        failure_type = None
                    elif point is None:
                        failure_type = "invalid_output"
                    elif state["openedId"] is not None:
                        failure_type = "wrong_product"
                    else:
                        failure_type = "no_details_opened"
                    row = {
                        "id": case_id, "width": width, "order": order, "product_id": product_id,
                        "instruction": instruction, "image": screenshot.name,
                        "image_sha256": hashlib.sha256(screenshot.read_bytes()).hexdigest(),
                        "reference": reference, "prediction": prediction,
                        "coordinate_trace": trace,
                        "point_hit": hit(point, reference["bbox"]),
                        "clicked_element": clicked_element, "state": state,
                        "success": success, "failure_type": failure_type,
                    }
                    rows.append(row)
                    with (args.out / "predictions.jsonl").open("a", encoding="utf-8") as stream:
                        stream.write(json.dumps(row) + "\n")
                    if not success:
                        driver.save_screenshot(str(args.out / f"{case_id}-after.png"))
                    print(f"{len(rows)}/24 {case_id} success={success}", flush=True)
        summary["completed"] = True
    except Exception as error:
        summary["completed"] = False
        summary["error"] = str(error)
        raise
    finally:
        driver.quit()
        summary["count"] = len(rows)
        summary["successes"] = sum(row["success"] for row in rows)
        summary["point_hits"] = sum(row["point_hit"] for row in rows)
        summary["failures"] = {
            reason: sum(row["failure_type"] == reason for row in rows)
            for reason in ("invalid_output", "wrong_product", "no_details_opened")
        }
        (args.out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(json.dumps(summary, indent=2), flush=True)
    if args.oracle_check and summary["successes"] != 24:
        raise RuntimeError("Oracle verification failed")


if __name__ == "__main__":
    main()
