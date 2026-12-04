"""vLLM general plugin for the FastQ text target."""
import json
from pathlib import Path


def register():
    from safetensors import safe_open
    from tools.artifact.reader import Artifact
    from vllm.model_executor.model_loader import register_model_loader
    from vllm.model_executor.model_loader.default_loader import DefaultModelLoader
    from fastq_text import iter_text_weights

    @register_model_loader("infernix_fastq")
    class FastQModelLoader(DefaultModelLoader):
        def get_all_weights(self, model_config, model):
            root = Path(model_config.model)
            with (root / "fastq.json").open() as handle:
                config = json.load(handle)
            entry = Path(config["artifact"])
            manifest = json.loads(Path(str(entry) + ".conversion.json").read_text())
            with Artifact(entry) as artifact:
                if manifest["artifact_id"] != artifact.artifact_id.hex():
                    raise ValueError("FastQ conversion manifest does not match the artifact")
                yield from iter_text_weights(artifact, manifest["methods"])
            index = json.loads((root / "model.safetensors.index.json").read_text())
            for shard in sorted(set(index["weight_map"].values())):
                with safe_open(root / shard, framework="pt") as weights:
                    for name in weights.keys():
                        yield name, weights.get_tensor(name)
