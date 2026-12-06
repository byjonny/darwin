"""Public, read-only CPU hosting for the Darwin Observatory.

Deploy with: modal deploy modal_observatory.py
This app does not import the training infrastructure, mount volumes, load model
weights, accept uploads, or run visitor-supplied code. No GPU is requested.
"""

from pathlib import Path

import modal

WEB_DIR = Path(__file__).parent / "web"
app = modal.App("darwin-observatory")
image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install("starlette==0.49.3")
    .add_local_dir(WEB_DIR, remote_path="/web")
)


@app.function(image=image, cpu=0.25, memory=256, max_containers=1, scaledown_window=60, timeout=60)
@modal.concurrent(max_inputs=100)
@modal.asgi_app()
def web():
    from starlette.applications import Starlette
    from starlette.routing import Mount
    from starlette.staticfiles import StaticFiles

    return Starlette(routes=[Mount("/", app=StaticFiles(directory="/web", html=True))])
