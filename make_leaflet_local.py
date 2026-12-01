from pathlib import Path

pages = [
    "index.html",
    "flood-map.html",
    "evacuation-centres.html",
    "evacuation-planning.html"
]

root = Path("frontend")

replacements = {
    "https://unpkg.com/leaflet@1.9.4/dist/leaflet.css":
        "assets/leaflet/leaflet.css",

    "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js":
        "assets/leaflet/leaflet.js"
}

for name in pages:
    path = root / name

    if not path.exists():
        print("NOT FOUND:", path)
        continue

    html = path.read_text(encoding="utf-8")
    original = html

    for old, new in replacements.items():
        html = html.replace(old, new)

    if html != original:
        path.write_text(html, encoding="utf-8")
        print("UPDATED:", name)
    else:
        print("No matching CDN references found:", name)

print("\nFinished replacing matching Leaflet CDN references.")
