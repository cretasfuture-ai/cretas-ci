"""Single runtime opt-in for the service and standalone Python jobs."""
import os
import sys


def aliyun_enabled() -> bool:
    return os.environ.get("LLM_ALIYUN_ENABLED") == "1"


def decision_cloud_enabled() -> bool:
    """Aliyun decisions require their own explicit grant, independent of generation."""
    return os.environ.get("LLM_ALIYUN_DECISION_ENABLED") == "1"


def glm_choice_enabled() -> bool:
    return os.environ.get("AI_DECISION_GLM_ENABLED") == "1"


def require_aliyun_script() -> None:
    if not aliyun_enabled():
        print("Aliyun is switched off (LLM_ALIYUN_ENABLED != 1)", file=sys.stderr)
        raise SystemExit(2)
