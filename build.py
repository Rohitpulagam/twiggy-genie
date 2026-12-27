"""Validate the static frontend. FastAPI serves these sources directly."""

from pathlib import Path
import re
import subprocess

web = Path("web")
subprocess.run(["node", "--check", web / "app.js"], check=True)
html = (web / "index.html").read_text()
js = (web / "app.js").read_text()
ids = re.findall('id="([^"]+)"', html)
assert len(set(ids)) == len(ids)
assert set(re.findall(r"\$\('([^']+)'\)", js)) <= set(ids)
assert (web / "style.css").stat().st_size
print("Static frontend ready")
