"""Recover named text checkpoint tensors from FastQ using the artifact's element bindings."""
import re

import torch
from tools.artifact.codecs.direct import decode_direct
from tools.artifact.codecs.fp8_g32 import dequantize_fp8_group_scaled
from tools.artifact.codecs.nvfp4 import decode_nvfp4_words
from tools.artifact.codecs.row_split import dequantize_row_split
from tools.convert.methods import _rht16_transform

from fastq_experts import iter_expert_weights


def dense_weight(artifact, obj):
    payload = artifact.read_object(obj.id)
    if obj.layout == "contiguous_le_v1":
        return decode_direct(payload, obj.format, obj.shape)
    if obj.layout == "row_split_k128_v1":
        return dequantize_row_split(payload, obj.format, obj.shape)
    if obj.layout == "g32_scale_rows16_v1":
        return dequantize_fp8_group_scaled(payload, obj.shape, dtype=torch.bfloat16)
    if obj.format != "nvfp4":
        raise ValueError(f"Unsupported text projection {obj.id}: {obj.format}")
    codes, scales, divisor = decode_nvfp4_words(payload, obj.shape)
    lut = torch.tensor([0, .5, 1, 1.5, 2, 3, 4, 6, 0, -.5, -1, -1.5, -2, -3, -4, -6], dtype=torch.float32)
    inverse = _rht16_transform(torch.eye(16)).T if "_rht16_" in obj.layout else None
    output = torch.empty(obj.shape, dtype=torch.bfloat16)
    for start in range(0, len(codes), 256):
        c = codes[start:start + 256]
        t = lut[torch.stack((c % 16, c // 16), -1).long()].reshape(len(c), -1, 16)
        t *= scales[start:start + len(c)].view(torch.float8_e4m3fn).float().unsqueeze(-1) / divisor
        if inverse is not None:
            t = t @ inverse
        output[start:start + len(c)] = t.flatten(1)
    return output


def iter_text_weights(artifact, methods):
    bindings = artifact.directory.bindings
    config = artifact.directory.components["text"]["config"]
    for method in sorted(methods, key=lambda item: item["method"] == "import_expert_bank"):
        names = method["parameters"]
        if not names or not all(n.startswith("text/") for n in names):
            continue
        obj = artifact.object(method["object"])
        if names[0].endswith("/expert_input_scales"):
            continue  # The grouped expert reader emits these alongside each matrix.
        if obj.layout == "nvfp4_expert_rg16_v1":
            prefix = method["sources"][0].split(":")[-1]
            yield from iter_expert_weights(artifact, obj, prefix)
            continue
        tensor = dense_weight(artifact, obj)
        pieces = {}
        for name, source in zip(names, method["sources"], strict=True):
            match = re.search(r":((?:model\.|lm_head\.)[\w.]+)", source)
            if not match:
                raise ValueError(f"Unmapped text source {source}")
            key = match.group(1)
            binding = bindings[name]
            part = tensor
            if "parts" in binding:
                (element_range,) = binding["parts"]
                if element_range["object"] != obj.id:
                    raise ValueError(f"Unexpected shared binding for {name}")
                begin, end = element_range["range"]
                part = tensor.flatten()[begin:end].reshape(-1, tensor.shape[-1])
            if source.startswith("transpose("):
                if "(2, 0, 1)" not in source:
                    raise ValueError(f"Unsupported transpose {source}")
                part = part.T.unsqueeze(1)
            pieces.setdefault(key, []).append(part)
        for key, parts in pieces.items():
            if len(parts) == 1:
                yield key, parts[0]
            elif key.endswith("self_attn.q_proj.weight"):
                q, gate = parts
                h = config["num_attention_heads"]
                yield key, torch.stack((q.reshape(h,-1,q.shape[-1]), gate.reshape(h,-1,q.shape[-1])),1).flatten(0,2)
            else:
                yield key, torch.cat(parts)
