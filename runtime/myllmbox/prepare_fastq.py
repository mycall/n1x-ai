"""Prepare the text-serving config and NVFP4 PLE mmap index for an Infernix FastQ artifact."""
import argparse
import json
from pathlib import Path
from shutil import copyfile

from fastq_ple import write_ple


def main():
    parser = argparse.ArgumentParser()
    for name in ("artifact", "volume", "base", "tokenizer", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    cfg = json.loads((args.base / "config.json").read_text())
    cfg["language_model_only"] = True
    rows = 2500012
    cfg["ple_quantization"] = {"format": "nvfp4", "shard_rows": rows}
    quant = cfg["quantization_config"]
    quant["quantized_layers"] = {
        key: {"quant_algo": "NVFP4", "group_size": 16}
        for key in quant["quantized_layers"]
        if key.startswith("model.language_model.layers.") and key.endswith(".mlp.experts")
    }
    for key in ("chat_template.jinja", "preprocessor_config.json", "generation_config.json"):
        copyfile(args.base / key, args.output / key)
    for key in ("tokenizer_config.json", "tokenizer.json"):
        copyfile(args.tokenizer / key, args.output / key)
    prefix = "model.language_model.layers.1.ple.ple_embedding.ngram_embedding"
    index = write_ple(args.volume, args.output, prefix, rows)
    for name, data in (("config.json", cfg), ("model.safetensors.index.json", {"weight_map": index}),
                       ("fastq.json", {"artifact": str(args.artifact.resolve(strict=True))})):
        (args.output / name).write_text(json.dumps(data))


if __name__ == "__main__":
    main()
