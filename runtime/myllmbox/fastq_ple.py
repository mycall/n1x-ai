"""Convert an Infernix NVFP4 PLE volume to named MyLLMBox mmap shards."""
import math
import os
from pathlib import Path
import struct

import numpy as np
from safetensors.numpy import save_file


def write_ple(volume: Path, directory: Path, prefix: str, shard_rows: int):
    with volume.open("rb") as stream:
        header = stream.read(4096)
    if header[:8] != b"NINFERNG":
        raise ValueError("Invalid n-gram file signature")
    version, offset, rows, width, per_block, block = struct.unpack_from("<IIQIII", header, 8)
    if (version, offset, width, per_block, block) != (1, 4096, 90, 45, 4096):
        raise ValueError("Expected NVFP4 n-gram volume with 160 features")
    blocks = math.ceil(rows / per_block)
    if volume.stat().st_size != offset + blocks * block:
        raise ValueError("Incorrect n-gram volume length")
    data = np.memmap(volume, dtype=np.uint8, mode="r", offset=offset, shape=(blocks, block))
    index = {}
    for number, first in enumerate(range(0, rows, shard_rows)):
        last = min(first + shard_rows, rows)
        start_block, skip = divmod(first, per_block)
        chunk = data[start_block:math.ceil(last / per_block), :per_block*width]
        values = chunk.reshape(-1, width)[skip:skip+last-first]
        tensors = {prefix+f".nvfp4_shard_{number}.packed": np.ascontiguousarray(values[:, :80]),
                   prefix+f".nvfp4_shard_{number}.scales": np.ascontiguousarray(values[:, 80:])}
        file = f"ple-{number:04}.safetensors"
        save_file(tensors, directory / (file+".partial"))
        os.replace(directory / (file+".partial"), directory / file)
        index.update(dict.fromkeys(tensors, file))
    return index
