from banira import create_app
from banira.update_bridge import start_outbox

app = create_app()
start_outbox(app)
