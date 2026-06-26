"""Model registry: short key -> HF id + serving knobs (decisions #3, #3a, #3b).

One model across all three entries: Llama-3.3-70B-Instruct, offline vLLM,
single H200 FP8 (or TP=2 bf16). Add models here; nothing else needs editing.
"""

MODELS = {
    "llama33-70b": {
        "hf_id": "meta-llama/Llama-3.3-70B-Instruct",
        # FP8 fits one H200 (141 GB) with KV headroom; set TENSOR_PARALLEL_SIZE=2
        # and quantization=None for bf16 on two GPUs instead.
        "quantization": "fp8",
        # long stimulus + ~44 items + JSON schema. The longest prompt ("Extreme
        # weather predictions" + battery) is ~5-6k tokens; with max_tokens=2048
        # that nears 8192, so 12288 (12*1024) gives comfortable headroom at
        # negligible KV-cache cost on an H200.
        "max_model_len": 12288,
    },
}

# Default model key for the pass.
DEFAULT_MODEL = "llama33-70b"


def resolve(model_key):
    """Return the registry entry for a model key (raises KeyError if unknown)."""
    if model_key not in MODELS:
        raise KeyError(
            f"unknown model key {model_key!r}; known: {', '.join(MODELS)}"
        )
    return MODELS[model_key]
