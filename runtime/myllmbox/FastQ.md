# FastQ text target in MyLLMBox

The `infernix_fastq` vLLM loader reads the Qwen3.8-Flash-Next FastQ-RHT16 artifact directly. It keeps routed experts in NVFP4, recovers their input scales, and expands dense matrices to the model compute dtype. RHT16 is folded into the dense weights at load time. This profile uses the full text target for generation with speculation disabled. Infernix MTP and vision are outside this profile.

From the n1x-ai root in PowerShell, select the installed MyLLMBox base image. The following commands assume the sibling Infernix checkout and the standard model filenames.

```powershell
$base = (Import-PowerShellDataFile ./config.local.psd1).Image
$src = (Resolve-Path ../Infernix-rtx-spark-n1x).Path
$models = (Resolve-Path "$HOME/models").Path
$stem = 'Qwen3.8-Flash-Next-NVIDIA-FP4-Local-Infernix'
wslc build --build-arg "BASE_IMAGE=$base" -f runtime/myllmbox/Dockerfile.fastq -t n1x-ai:fastq-mbx runtime/myllmbox
wslc run --rm --entrypoint n1x-prepare-fastq -v "${models}:/models" n1x-ai:fastq-mbx --base /models/Qwen3.8-Flash-Next-FP4-Local --tokenizer /models/Qwen3.8-Flash-Next-W4A16-AutoRound-hybrid --artifact "/models/$stem-FastQ-RHT16/$stem-FastQ-RHT16.infernix" --volume "/models/$stem-FastQ-RHT16/$stem.ngram" --output /models/FastQ-MyLLMBox
```

Preparation creates a new directory and writes a 128-shard copy of the PLE codes and scales. Keep the original model shards and conversion manifest at the mounted paths. The runtime builds its NVMe map on first load and reuses its private cache volume on subsequent starts.

```powershell
wslc run -d --name n1x-fastq-mbx --gpus all -p 127.0.0.1:18013:8000 `
  -e MBX_PLE_MMAP=1 -e MBX_PLE_MMAP_MODE=nvme -e MBX_PLE_MMAP_PREWARM=0 -e MBX_PLE_ASYNC=1 `
  -v "${src}:/source:ro" -v "${models}:/models:ro" -v n1x-fastq-ple-cache:/cache `
  n1x-ai:fastq-mbx serve /models/FastQ-MyLLMBox --load-format infernix_fastq --language-model-only `
  --served-model-name fastq-mbx qwen/qwen38fn-best --max-model-len 262144 --max-num-seqs 4 `
  --max-num-batched-tokens 8192 --block-size 4096 --mamba-ssm-cache-dtype float32 --enforce-eager `
  --gpu-memory-utilization 0.04 --kv-cache-memory-bytes 16106127360 --kv-cache-dtype fp8 `
  --kernel-config '{"moe_backend":"marlin"}' --engram-config '{"cpu_offload":false}' `
  --enable-auto-tool-choice --tool-call-parser qwen3_xml --reasoning-parser qwen3
```

The KV pool is specified in bytes. The utilization setting controls a separate startup check against guest-visible free memory. The API listens at `http://127.0.0.1:18013/v1`. Use `wslc logs n1x-fastq-mbx` to inspect initialization and `wslc stop n1x-fastq-mbx` to release the GPU.
