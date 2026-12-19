"""Entry point for uvicorn: `uvicorn flyp_api.main:app`."""
from .app import create_app

app = create_app()
