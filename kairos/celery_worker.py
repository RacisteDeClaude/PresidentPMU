import os
from app import create_app
from app.tasks.celery_app import init_celery

flask_app = create_app(os.environ.get("FLASK_ENV", "development"))
celery = init_celery(flask_app)
