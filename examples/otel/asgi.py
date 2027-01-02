"""
The application of Starlette, the project of the web server inside:
``uvicorn asgi:app``, from its root, one worker: of several each would answer
Prometheus by its own metrics.
"""

__all__ = ("app",)

from ingot_starlette.runner import StarletteRunner

from project import EchoWebProject

app = StarletteRunner(EchoWebProject)
