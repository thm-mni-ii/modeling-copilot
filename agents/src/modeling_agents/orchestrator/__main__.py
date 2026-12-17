import uvicorn

from ..settings import Settings
from .server import app

uvicorn.run(app, host="0.0.0.0", port=Settings.from_env().port)
