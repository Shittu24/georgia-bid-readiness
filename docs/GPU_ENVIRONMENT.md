# Recorded final inference environment

- Python 3.11; PyTorch 2.14.0+cu126.
- Transformers 5.17.0; Accelerate 1.15.0; bitsandbytes 0.50.1; jsonschema 4.23.0.
- NVIDIA GeForce RTX 3090 for the final run.
- Qwen/Qwen2.5-3B-Instruct, revision aa8e72537993ba99e69dfaafa59ed015b17504d1.
- NF4 double quantization, float32 compute, eager attention, greedy decoding, repetition penalty 1.0, 2048 maximum output tokens.

Use the school's compatible PyTorch/CUDA installation. Do not replace it merely to recreate these versions on a different GPU. The runner imports the course-provided `cs7050_receipt.py` from the project parent directory; that helper is an external course dependency. The completed final experiment can be inspected without installing GPU dependencies or running the model again.
