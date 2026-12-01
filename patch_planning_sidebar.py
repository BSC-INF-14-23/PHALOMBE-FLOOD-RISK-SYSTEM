from pathlib import Path
import shutil

file = Path("frontend/evacuation-planning.html")
html = file.read_text(encoding="utf-8")

backup = Path("frontend/evacuation-planning.backup-before-icon-sidebar.html")
if not backup.exists():
    shutil.copy2(file, backup)

old = '<div class="app" id="app">'
new = '<div class="app rail" id="app">'

if old not in html:
    raise SystemExit("Could not find the app container. No changes made.")

html = html.replace(old, new, 1)

extra_css = """
/* Evacuation Planning ONLY: compact icon-only sidebar */
#app.rail .side-wrap {
    width: 64px;
}
#app.rail .sidebar {
    width: 64px;
    padding: 12px 8px;
}
#app.rail .nav-item {
    width: 46px;
    height: 44px;
    padding: 0;
    margin: 0 auto 7px;
    justify-content: center;
    gap: 0;
}
#app.rail .nav-item span {
    display: none;
}
#app.rail .nav-item svg {
    width: 20px;
    height: 20px;
    flex: none;
}
#app.rail.menu-open .side-wrap {
    width: 64px;
}
#app.rail.menu-open .sidebar {
    width: 230px;
}
#app.rail.menu-open .nav-item {
    width: 100%;
    justify-content: flex-start;
    padding: 10px 12px;
    gap: 10px;
}
#app.rail.menu-open .nav-item span {
    display: inline;
}
"""

html = html.replace("</head>", "<style>\n" + extra_css + "\n</style>\n</head>", 1)
file.write_text(html, encoding="utf-8")

print("SUCCESS: Evacuation Planning sidebar is now icon-only.")
print("Other pages were not modified.")
print("Backup:", backup)
