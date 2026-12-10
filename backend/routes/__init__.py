from backend.routes.auth_routes import auth_bp
from backend.routes.dashboard_routes import dashboard_bp
from backend.routes.dataset_routes import dataset_bp
from backend.routes.predict_routes import predict_bp
from backend.routes.rule_routes import rule_bp

__all__ = ["auth_bp", "dashboard_bp", "dataset_bp", "predict_bp", "rule_bp"]
