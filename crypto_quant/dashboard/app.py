from flask import Flask

from dashboard.chart_api import chart_bp
from dashboard.auth import auth_bp
from dashboard.routes import (
    pages_bp,
    overview_bp,
    backtest_bp,
    compare_bp,
    risk_bp,
    live_bp,
    exchanges_bp,
    sandbox_bp,
    config_bp,
    health_bp,
)

app = Flask(__name__)

app.register_blueprint(auth_bp)
app.register_blueprint(chart_bp)
app.register_blueprint(pages_bp)
app.register_blueprint(overview_bp)
app.register_blueprint(backtest_bp)
app.register_blueprint(compare_bp)
app.register_blueprint(risk_bp)
app.register_blueprint(live_bp)
app.register_blueprint(exchanges_bp)
app.register_blueprint(sandbox_bp)
app.register_blueprint(config_bp)
app.register_blueprint(health_bp)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8501, debug=False)
