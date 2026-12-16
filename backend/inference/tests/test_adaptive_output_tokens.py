from backend.inference.router import effective_output_tokens


def test_explicit_output_ceiling_is_never_expanded():
    provider = {"kind": "ollama_cloud", "max_output_tokens": 128}
    assert effective_output_tokens({"max_tokens": 8192}, provider, automatic=False) == 128
    assert effective_output_tokens({"max_tokens": 32}, provider, automatic=False) == 32


def test_adaptive_targets_respect_all_ceilings():
    provider = {"max_output_tokens": 4096, "model_max_output_tokens": 2048,
                "global_max_output_tokens": 1024}
    assert effective_output_tokens({"axx_task": "cad"}, provider, automatic=True) == 1024
    assert effective_output_tokens({"axx_task": "plan"}, provider, automatic=True) == 512
    assert effective_output_tokens({"axx_task": "classification"}, provider, automatic=True) == 96
    assert effective_output_tokens({}, provider, automatic=False) is None
