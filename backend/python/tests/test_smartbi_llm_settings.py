from smartbi.config import Settings


def test_legacy_clients_do_not_default_to_cloud_endpoints(monkeypatch):
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_VL_BASE_URL", raising=False)
    settings = Settings(_env_file=None)
    assert settings.llm_base_url == settings.llm_vl_base_url == ""


def test_legacy_llm_environment_overrides(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "https://text.example.invalid/v1")
    monkeypatch.setenv("LLM_VL_BASE_URL", "https://vision.example.invalid/v1")
    monkeypatch.setenv("LLM_MODEL", "custom-text")
    monkeypatch.setenv("LLM_VL_MODEL", "custom-vision")
    settings = Settings(_env_file=None)
    assert settings.llm_base_url == "https://text.example.invalid/v1"
    assert settings.llm_vl_base_url == "https://vision.example.invalid/v1"
    assert settings.llm_model == "custom-text"
    assert settings.llm_vl_model == "custom-vision"
