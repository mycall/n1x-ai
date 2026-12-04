"""Load dense FastQ NVFP4 projections for the MyLLMBox Marlin W4A16 path."""
import torch
from tools.artifact.codecs.nvfp4 import decode_nvfp4_words
from vllm.model_executor.layers.quantization.utils.marlin_utils_fp4 import (
    apply_fp4_marlin_linear,
    prepare_fp4_layer_for_marlin,
)


class FastQLinear(torch.nn.Module):
    def __init__(self, artifact, obj, device):
        super().__init__()
        if obj.layout not in ("block_scale_k16_m128x4_v1", "block_scale_k16_m128x4_rht16_v1"):
            raise ValueError(f"Unsupported FastQ dense layout: {obj.layout}")
        self.output_size_per_partition, self.input_size_per_partition = obj.shape
        self.params_dtype = torch.bfloat16
        codes, scales, divisor = decode_nvfp4_words(artifact.read_object(obj.id), obj.shape)
        self.weight = torch.nn.Parameter(codes.to(device), requires_grad=False)
        self.weight_scale = torch.nn.Parameter(scales.view(torch.float8_e4m3fn).to(device), requires_grad=False)
        self.weight_global_scale = torch.nn.Parameter(divisor.reciprocal().to(device), requires_grad=False)
        self.register_buffer("rotation", None)
        if obj.layout.endswith("_rht16_v1"):
            from tools.convert.methods import _rht16_transform

            self.rotation = _rht16_transform(torch.eye(16, device=device))
        prepare_fp4_layer_for_marlin(self)

    def forward(self, x):
        if self.rotation is not None:
            x = (x.float().reshape(-1, 16) @ self.rotation).reshape(x.shape)
        return apply_fp4_marlin_linear(
            x.to(self.params_dtype).contiguous(), self.weight, self.weight_scale,
            self.weight_global_scale, None, self.output_size_per_partition, self.input_size_per_partition,
        )
