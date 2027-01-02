"""No downloads, accounts, or CUDA required. Run with pytest in the reranker env."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import torch
from transformers import XLMRobertaConfig, XLMRobertaForSequenceClassification

# The backend Python Gate already has CPU Torch and Transformers.
source = Path(__file__).resolve().parents[3] / "scripts" / "rerank-service" / "packed_xlmr.py"
spec = importlib.util.spec_from_file_location("packed_xlmr", source)
packed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(packed)


@pytest.fixture(scope="module")
def tiny():
    config = XLMRobertaConfig(
        vocab_size=256, hidden_size=32, num_attention_heads=4, intermediate_size=64,
        num_hidden_layers=2, max_position_embeddings=160, num_labels=1,
    )
    with torch.random.fork_rng(devices=[]):
        torch.random.default_generator.manual_seed(412)
        return XLMRobertaForSequenceClassification(config).eval()


def inputs(lengths):
    cols = torch.arange(max(lengths))
    mask = cols < torch.tensor(lengths)[:, None]
    ids = torch.randint(3, 256, mask.shape, generator=torch.Generator().manual_seed(25))
    ids[:, 0] = 0
    return {"input_ids": ids.masked_fill(~mask, 1), "attention_mask": mask.long()}


@pytest.mark.parametrize("lengths", [[7, 2, 11, 3], [128, 3, 19] * 9, [128, 31, 97] * 16])
def test_packed_matches_dense_and_preserves_order(tiny, lengths):
    tokens = inputs(lengths)
    with torch.inference_mode():
        expected = tiny(**tokens).logits
    actual = packed.packed_logits(tiny, tokens)
    torch.testing.assert_close(actual, expected, atol=1e-6, rtol=1e-5)
    # Altering one candidate must not change other candidates, even in a compact buffer.
    tokens["input_ids"][0, 1:] = 12
    changed = packed.packed_logits(tiny, tokens)
    assert not torch.equal(actual[0], changed[0])
    torch.testing.assert_close(actual[1:], changed[1:], atol=0, rtol=0)


@pytest.mark.parametrize("index", [0, 1, 2])
def test_each_projection_can_veto_compaction(tiny, index):
    layer = tiny.roberta.encoder.layer[0]
    projections = [layer.attention.self.query, layer.intermediate.dense, layer.output.dense]
    with torch.inference_mode():
        assert packed.matching_projections(tiny, 4000, 2048)
        # Simulate a GPU selecting a different reduction order on the shorter input.
        hook = projections[index].register_forward_hook(
            lambda module, inputs, out: out + 0.0001 if len(out) == 2048 else out
        )
        try:
            assert not packed.matching_projections(tiny, 4000, 2048)
        finally:
            hook.remove()


def test_incompatible_encoder_uses_stock(tiny):
    assert not packed.supported(SimpleNamespace(model=tiny), "7.0.0")
    encoder = SimpleNamespace(model=tiny, activation_fn=torch.nn.Sigmoid())
    assert not packed.supported(encoder, "5.2.0")  # CPU
    assert packed.try_packed(SimpleNamespace(model=None), [("q", "d")] * 50, "5.2.0") is None


@pytest.mark.parametrize("n", [1, 19, 65, 100])
def test_small_and_multibatch_requests_skip_fast_path(n):
    assert packed.try_packed(None, [("q", "d")] * n, "5.2.0") is None


@pytest.mark.parametrize("version", ["5.2.0", "6.1.0"])
def test_density_cutoff_and_activation(monkeypatch, version):
    monkeypatch.setattr(packed, "supported", lambda *_: True)
    pairs = [("q", "d")] * 64
    encoder = SimpleNamespace(model=None, tokenizer=Mock(), activation_fn=torch.nn.Sigmoid())
    predict = Mock(return_value=torch.linspace(-3, 3, 64, dtype=torch.float16).reshape(-1, 1))
    monkeypatch.setattr(packed, "packed_logits", predict)
    encoder.tokenizer.return_value = inputs([120] * 63 + [128])
    assert packed.try_packed(encoder, pairs, version) is None
    predict.assert_not_called()
    encoder.tokenizer.return_value = inputs([6] * 63 + [128])
    check = Mock(return_value=False)
    monkeypatch.setattr(packed, "matching_projections", check)
    assert packed.try_packed(encoder, pairs, version) is None
    check.assert_called_once_with(encoder.model, 8192, packed.MIN_ROWS)
    predict.assert_not_called()
    check.return_value = True
    result = packed.try_packed(encoder, pairs, version)
    predict.assert_called_once()
    logits = predict.return_value
    expected = logits.float() if version == "6.1.0" else logits
    assert result == expected.sigmoid().flatten().float().tolist()
