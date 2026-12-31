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


def test_reasoning_headroom_raises_only_adaptive_targets_within_ceilings():
    from backend.inference.router import reasoning_headroom
    cloud = {"kind": "ollama_cloud"}
    assert reasoning_headroom({"axx_task": "vision"}, {"max_tokens": 512}, cloud) == 4096
    assert reasoning_headroom({"axx_task": "code"}, {"max_tokens": 2048}, cloud) == 8192
    # A caller's explicit budget is never expanded.
    assert reasoning_headroom({"max_tokens": 512}, {"max_tokens": 512}, cloud) is None
    # Configured ceilings stay binding; nothing to raise means no retry.
    assert reasoning_headroom({}, {"max_tokens": 512}, {"max_output_tokens": 1024}) == 1024
    assert reasoning_headroom({}, {"max_tokens": 1024}, {"max_output_tokens": 1024}) is None
    # Unknown ceiling outside Ollama Cloud: no guess.
    assert reasoning_headroom({}, {"max_tokens": 512}, {"kind": "openai_compatible"}) is None
