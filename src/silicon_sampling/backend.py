"""Layer 1 — the only file that touches vLLM (soft import).

``OfflineVLLMBackend`` runs vLLM **in-process** (`from vllm import LLM`,
`.chat()` on the whole batch — not an HTTP server), with guided-JSON decoding
(XGrammar) to enforce the response schema. ``MockBackend`` is a dependency-free
stand-in that emits schema-valid random JSON so the whole pipeline (personas ->
prompt -> parse -> raw CSV -> make clean) can be exercised on a laptop without a
GPU. The mock is for plumbing tests ONLY and must never produce a deposited
prediction file.
"""

import json
import random

try:  # so non-GPU machines (laptop, login node, analysis pipeline) can import
    from vllm import LLM, SamplingParams
except ImportError:  # pragma: no cover - exercised only off-cluster
    LLM = None
    SamplingParams = None

# Structured/guided JSON decoding. The API moved across vLLM versions:
#   v0.19+ (V1 engine): SamplingParams(structured_outputs=StructuredOutputsParams(json=...))
#   older builds:       SamplingParams(guided_decoding=GuidedDecodingParams(json=...))
# Support whichever this container ships (prefer the newer one).
try:
    from vllm.sampling_params import StructuredOutputsParams
except Exception:  # pragma: no cover
    StructuredOutputsParams = None

try:  # guided decoding moved around across vLLM versions; tolerate both homes
    from vllm.sampling_params import GuidedDecodingParams
except Exception:  # pragma: no cover
    try:
        from vllm import GuidedDecodingParams  # type: ignore
    except Exception:
        GuidedDecodingParams = None


class OfflineVLLMBackend:
    """Offline in-process vLLM with guided-JSON decoding."""

    name = "offline_vllm"

    def __init__(self, model_path, tensor_parallel_size=1,
                 gpu_memory_utilization=0.90, max_model_len=8192,
                 quantization=None):
        if LLM is None:
            raise ImportError(
                "vLLM not found. Run inside the vllm/vllm-openai Apptainer "
                "container (see docs/vllm_offline_setup_guide.md), or use "
                "--dry-run for the dependency-free mock backend."
            )
        kw = dict(
            model=model_path,
            tensor_parallel_size=tensor_parallel_size,
            gpu_memory_utilization=gpu_memory_utilization,
            max_model_len=max_model_len,
            trust_remote_code=True,
        )
        if quantization:
            kw["quantization"] = quantization
        self.llm = LLM(**kw)

    def chat_batch(self, conversations, schema=None, temperature=0.9, top_p=1.0,
                   max_tokens=2048, n=1, seed=None):
        """Run one batched `.chat()` over all conversations.

        Returns a list (one entry per conversation) of lists of `n` raw
        completion strings. Guided JSON (when `schema` is given) constrains every
        completion to the response schema via XGrammar.
        """
        so_kwargs = {}
        if schema is not None:
            if StructuredOutputsParams is not None:
                so_kwargs["structured_outputs"] = StructuredOutputsParams(json=schema)
            elif GuidedDecodingParams is not None:
                so_kwargs["guided_decoding"] = GuidedDecodingParams(json=schema)
            else:  # pragma: no cover
                raise RuntimeError(
                    "No structured-output API found in this vLLM build (neither "
                    "StructuredOutputsParams nor GuidedDecodingParams); cannot "
                    "enforce the JSON schema."
                )
        params = SamplingParams(
            temperature=temperature,
            top_p=top_p,
            max_tokens=max_tokens,
            n=n,
            seed=seed,
            **so_kwargs,
        )
        outputs = self.llm.chat(
            conversations, params, use_tqdm=True,
            # our reasoning lives in a JSON field; suppress any native <think>
            chat_template_kwargs={"enable_thinking": False},
        )
        return [[o.text for o in out.outputs] for out in outputs]


class OllamaBackend:
    """Local Ollama backend for faithful off-cluster testing (e.g. llama3.1:8b).

    Uses Ollama's schema-constrained output (`format` = JSON schema) to mirror the
    vLLM guided-JSON path, over the local HTTP API (stdlib only). NOT the
    production backend — it's for validating that prompts go in and structured
    responses come back as intended before the real H200 run.
    """

    name = "ollama"

    def __init__(self, model_name="llama3.1:8b", host="http://localhost:11434",
                 timeout=600):
        self.model_name = model_name
        self.url = host.rstrip("/") + "/api/chat"
        self.timeout = timeout

    def _one(self, messages, schema, temperature, top_p, max_tokens, seed):
        import json as _json
        import urllib.request
        payload = {
            "model": self.model_name,
            "messages": messages,
            "stream": False,
            "format": schema,
            "options": {
                "temperature": temperature,
                "top_p": top_p,
                "num_predict": max_tokens,
            },
        }
        if seed is not None:
            payload["options"]["seed"] = int(seed)
        req = urllib.request.Request(
            self.url, data=_json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            body = _json.loads(resp.read().decode("utf-8"))
        return body["message"]["content"]

    def chat_batch(self, conversations, schema=None, temperature=0.9, top_p=1.0,
                   max_tokens=2048, n=1, seed=None):
        if schema is None:
            raise ValueError("OllamaBackend requires a schema.")
        out = []
        for i, conv in enumerate(conversations):
            draws = []
            for k in range(n):
                s = None if seed is None else int(seed) + i * 1000 + k
                draws.append(self._one(conv, schema, temperature, top_p, max_tokens, s))
            out.append(draws)
        return out


class MockBackend:
    """Dependency-free stand-in. Emits schema-valid random JSON. TEST ONLY.

    Honours the JSON schema's per-field bounds/enums so downstream parsing,
    cleaning and validation can be checked without a model. Numbers are random
    (seeded for reproducibility) and carry NO predictive meaning.
    """

    name = "mock"

    def __init__(self, *args, **kwargs):
        pass

    def _gen(self, key, spec, rng):
        """Generate one schema-valid value (recurses into nested objects)."""
        if key == "reasoning":
            return "(mock) answering quickly in character."
        if "enum" in spec:
            return rng.choice(spec["enum"])
        t = spec.get("type")
        if t == "object":
            return {k: self._gen(k, s, rng)
                    for k, s in spec.get("properties", {}).items()}
        if t == "integer":
            return rng.randint(spec.get("minimum", 0), spec.get("maximum", 100))
        if t == "number":
            return round(rng.uniform(spec.get("minimum", 0), spec.get("maximum", 100)), 1)
        return ""

    def _one(self, schema, rng):
        obj = {k: self._gen(k, s, rng)
               for k, s in schema.get("properties", {}).items()}
        return json.dumps(obj)

    def chat_batch(self, conversations, schema=None, temperature=0.9, top_p=1.0,
                   max_tokens=2048, n=1, seed=None):
        if schema is None:
            raise ValueError("MockBackend requires a schema.")
        base = 0 if seed is None else int(seed)
        out = []
        for i in range(len(conversations)):
            rng = random.Random(base + i)
            out.append([self._one(schema, rng) for _ in range(n)])
        return out
