"""Stream FastQ routed expert weights under the names consumed by the MyLLMBox loader.

Requires the sibling Infernix checkout on PYTHONPATH. The caller supplies the
source prefix from the conversion manifest. Activation scales are read from the companion binding.
"""
from tools.artifact.codecs.direct import decode_direct
from tools.artifact.codecs.nvfp4_expert import decode_nvfp4_expert_bank_words
from tools.artifact.layouts import expert_bank_geometry
import torch


def iter_expert_weights(artifact, obj, prefix, batch_size=8):
    if obj.layout != "nvfp4_expert_rg16_v1" or batch_size < 1:
        raise ValueError("Expected an NVFP4 expert bank and a positive batch size")
    experts, hidden, intermediate = obj.shape
    bindings = artifact.directory.bindings
    bank_names = [name for name, binding in bindings.items() if binding.get("object") == obj.id and name.endswith("/moe/experts")]
    if len(bank_names) != 1:
        raise ValueError(f"Expected one routed expert binding for {obj.id}")
    activation_binding = bindings.get(bank_names[0].removesuffix("/experts") + "/expert_input_scales")
    activation_scales = None
    if activation_binding is not None:
        scale_obj = artifact.object(activation_binding["object"])
        if scale_obj.format != "fp32" or tuple(scale_obj.shape) != (experts, 3):
            raise ValueError(f"Invalid expert activation scales for {obj.id}")
        activation_scales = decode_direct(artifact.read_object(scale_obj.id), scale_obj.format, scale_obj.shape)
    geometry = expert_bank_geometry(obj.format, obj.shape)
    scales = artifact.read_range(obj.offset + geometry.multiplier_offset, experts * 12)
    for first in range(0, experts, batch_size):
        count = min(batch_size, experts - first)
        start = obj.offset + first * geometry.record_stride
        records = artifact.read_range(start, count * geometry.record_stride)
        payload = records + scales[first * 12:(first + count) * 12]
        words = decode_nvfp4_expert_bank_words(payload, (count, hidden, intermediate))
        for row in range(count):
            for col, part in enumerate(("gate", "up", "down")):
                path = f"{prefix}.{first + row}.{part}_proj"
                yield path + ".weight", words[part + "_codes"][row]
                yield path + ".weight_scale", words[part + "_scales"][row].view(torch.float8_e4m3fn)
                yield path + ".weight_scale_2", words["multipliers"][row, col].reshape(1)
                if activation_scales is not None:
                    yield path + ".input_scale", activation_scales[first + row, col].reshape(1)
