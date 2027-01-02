"""Padding-free projections and FFNs for the Stage XLM-R cross-encoder.

Keep the original embedding/position logic and the original per-pair SDPA mask.
Only token-independent operations see a compact matrix. No model mutation,
shared scratch buffers, score cache, or cross-request batching.
"""
from __future__ import annotations

import torch
import torch.nn.functional as F


# Very small FP16 GEMMs on the RTX 3060 can change the accumulation order.
# Keep at least this many rows in the linear layers; extra rows never enter SDPA.
MIN_ROWS = 2048


def supported(encoder, version: str) -> bool:
    """Restrict the fast path to the single-head architecture and APIs tested."""
    model = encoder.model
    if type(model).__name__ != "XLMRobertaForSequenceClassification":
        return False
    cfg = model.config
    return (
        version.startswith(("5.2.", "6.1."))
        and (not version.startswith("6.") or len(encoder) == 1)
        and not getattr(encoder, "default_prompt_name", None)
        and type(encoder.activation_fn) is torch.nn.Sigmoid
        and not model.training
        and model.device.type == "cuda"
        and model.dtype == torch.float16
        and cfg.num_labels == 1
        and not cfg.is_decoder
        and not cfg.add_cross_attention
        and getattr(cfg, "position_embedding_type", "absolute") == "absolute"
        and getattr(cfg, "_attn_implementation", None) == "sdpa"
        and encoder.tokenizer.padding_side == "right"
        and encoder.tokenizer.model_max_length == 128
    )


@torch.inference_mode()
def packed_logits(model, tokens):
    """Return [batch, 1] logits. Mask and indices are prepared once on CPU."""
    mask = tokens["attention_mask"]
    batch, width = mask.shape
    device = model.device
    live = mask.flatten().nonzero().flatten().to(device)
    # Right padding and the leading <s> place each CLS at the previous row end.
    lengths = mask.sum(dim=1)
    cls = (lengths.cumsum(dim=0) - lengths).to(device)
    embeddings = model.roberta.embeddings
    inputs = {k: v.to(device) for k, v in tokens.items() if k in ("input_ids", "token_type_ids")}
    hidden = embeddings(**inputs).flatten(0, 1).index_select(0, live)
    count = live.numel()
    extra = max(0, MIN_ROWS - count)
    if extra:
        hidden = F.pad(hidden, (0, 0, 0, extra))
    dim = hidden.shape[1]
    heads = model.config.num_attention_heads
    bias = (1.0 - mask[:, None, None, :].to(device, dtype=hidden.dtype)) * torch.finfo(hidden.dtype).min

    def restore_heads(projected):
        # Each pair keeps its own sequence axis. Never attend across candidates.
        dense = projected.new_zeros((batch * width, dim))
        dense.index_copy_(0, live, projected[:count])
        return dense.view(batch, width, heads, -1).transpose(1, 2)

    for layer in model.roberta.encoder.layer:
        att = layer.attention.self
        context = F.scaled_dot_product_attention(
            restore_heads(att.query(hidden)),
            restore_heads(att.key(hidden)),
            restore_heads(att.value(hidden)),
            attn_mask=bias,
        )
        active = context.transpose(1, 2).reshape(-1, dim).index_select(0, live)
        if extra:
            active = F.pad(active, (0, 0, 0, extra))
        x = layer.attention.output(active, hidden)
        hidden = layer.output(layer.intermediate(x), x)
    return model.classifier(hidden.index_select(0, cls).unsqueeze(1))


def matching_projections(model, dense_rows, compact_rows):
    """Probe the three FP16 GEMM shapes before switching row counts.

    The GPU may select a different reduction order for a different row count.
    Use model weights as reproducible inputs, never request data. Compare a
    sample of output rows exactly and discard each large buffer immediately.
    """
    layer = model.roberta.encoder.layer[0]
    for linear in (layer.attention.self.query, layer.intermediate.dense, layer.output.dense):
        sample = linear.weight[:16]

        def project(n):
            rows = sample.repeat((n + 15) // 16, 1)[:n]
            return linear(rows)[:16].clone()

        if not torch.equal(project(dense_rows), project(compact_rows)):
            return False
    return True


@torch.inference_mode()
def try_packed(encoder, pairs, version: str):
    # Keep CrossEncoder's own batching for >64 and avoid overhead on small requests.
    if not 20 <= len(pairs) <= 64 or not supported(encoder, version):
        return None
    tokens = encoder.tokenizer(pairs, padding=True, truncation=True, max_length=128, return_tensors="pt")
    mask = tokens["attention_mask"]
    # Compaction is not worthwhile if fewer than 20% of token slots are padding.
    compact_rows = max(MIN_ROWS, int(mask.sum()))
    if compact_rows * 5 > mask.numel() * 4:
        return None
    if not matching_projections(encoder.model, mask.numel(), compact_rows):
        return None
    logits = packed_logits(encoder.model, tokens)
    # Sentence Transformers 6 upcasts before activation. 5 activates in model dtype.
    if version.startswith("6."):
        logits = logits.float()
    return encoder.activation_fn(logits).squeeze(-1).float().cpu().tolist()
