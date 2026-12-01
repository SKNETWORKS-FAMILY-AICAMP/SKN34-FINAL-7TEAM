"""Automatically train a local Qwen action adapter from verified review approvals."""
import gc
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import random
from tempfile import TemporaryDirectory
import time

import torch
from peft import LoraConfig, TaskType, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer

from qwen_dataset import Dataset, SYSTEM, encode, read_approvals, same_state

MODEL = "Qwen/Qwen3-0.6B"
ROOT = Path(os.environ.get("CAIFE_QWEN_TRAINING_DIR", "/training"))
MAX_STEPS = max(0, int(os.environ.get("CAIFE_QWEN_MAX_STEPS", "0")))
MIN_APPROVALS = max(1, int(os.environ.get("CAIFE_QWEN_MIN_EXAMPLES", "12")))
SEQUENCE_SIZE = 768
POLL_SECONDS = 60
log = logging.getLogger(__name__)


def write_status(state, **details):
    path = ROOT / "status.json"
    temp = path.with_suffix(".tmp")
    temp.write_text(encode({"state": state, "model": MODEL, "updated_at": int(time.time()), **details}), encoding="utf-8")
    temp.replace(path)


def prompt_tokens(tokenizer, data):
    return tokenizer.apply_chat_template(
        [{"role": "system", "content": SYSTEM}, {"role": "user", "content": encode(data)}],
        tokenize=True, add_generation_prompt=True, enable_thinking=False,
    )


def evaluate(model, tokenizer, dataset, holdout):
    model.eval()
    model.config.use_cache = True
    correct, valid = 0, 0
    times = []
    with torch.inference_mode():
        for text, spec, context, prepared, prompt in holdout:
            inputs = torch.tensor([prompt_tokens(tokenizer, prompt)])
            started = time.perf_counter()
            output = model.generate(input_ids=inputs, attention_mask=torch.ones_like(inputs),
                                    max_new_tokens=120, do_sample=False, use_cache=True)
            times.append(round((time.perf_counter() - started) * 1000))
            try:
                answer = json.loads(tokenizer.decode(output[0, inputs.shape[1]:], skip_special_tokens=True))
                if not isinstance(answer, dict) or set(answer) != {"actions"}:
                    continue
                after = dataset.apply(answer["actions"], prepared, text, spec["initial"], context)
            except Exception:
                continue
            valid += 1
            correct += int(not same_state(after, spec["expected"]))
    times.sort()
    return {"passed": correct, "valid": valid, "total": len(holdout),
            "median_ms": times[len(times) // 2], "p95_ms": times[math.ceil(.95 * len(times)) - 1]}


def train(version, dataset, examples, approved, source_signature):
    write_status("loading", approved=approved, eligible=len(examples))
    torch.manual_seed(42)
    tokenizer = AutoTokenizer.from_pretrained(MODEL, trust_remote_code=False)
    base = AutoModelForCausalLM.from_pretrained(
        MODEL, dtype=torch.float32, trust_remote_code=False, use_safetensors=True,
    )
    prepared = []
    for data, target in examples:
        prompt = prompt_tokens(tokenizer, data)
        answer = tokenizer.encode(encode(target), add_special_tokens=False) + [tokenizer.eos_token_id]
        total = prompt + answer
        if len(total) <= SEQUENCE_SIZE and len(answer) <= 120:
            prepared.append((total, answer))
        if MAX_STEPS and len(prepared) >= MAX_STEPS:
            break
    minimum = min(MIN_APPROVALS, MAX_STEPS) if MAX_STEPS else MIN_APPROVALS
    if len(prepared) < minimum:
        write_status("waiting", approved=approved, eligible=len(examples), trainable=len(prepared),
                     minimum=minimum)
        return None
    holdout = list(dataset.holdout())
    write_status("evaluating_base", approved=approved, eligible=len(examples), steps=len(prepared))
    before = evaluate(base, tokenizer, dataset, holdout)
    model = get_peft_model(base, LoraConfig(
        r=8, lora_alpha=16, lora_dropout=0, bias="none",
        target_modules=["q_proj", "v_proj"], task_type=TaskType.CAUSAL_LM,
    ))
    model.config.use_cache = False
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model.train()
    parameters = [param for param in model.parameters() if param.requires_grad]
    optimizer = torch.optim.AdamW(parameters, lr=2e-4)
    random.Random(42).shuffle(prepared)
    losses = []
    write_status("training", approved=approved, eligible=len(examples), step=0, steps=len(prepared))
    for step, (tokens, answer) in enumerate(prepared, 1):
        inputs = torch.tensor([tokens])
        output = model(input_ids=inputs, attention_mask=torch.ones_like(inputs), logits_to_keep=len(answer) + 1)
        # Only answer positions contribute to the supervised loss.
        loss = torch.nn.functional.cross_entropy(output.logits[0, :-1].contiguous(), torch.tensor(answer))
        if not torch.isfinite(loss):
            raise RuntimeError("Non-finite training loss")
        loss.backward()
        torch.nn.utils.clip_grad_norm_(parameters, 1.0)
        optimizer.step()
        optimizer.zero_grad(set_to_none=True)
        losses.append(float(loss.detach()))
        write_status("training", approved=approved, eligible=len(examples), step=step, steps=len(prepared))
    model.gradient_checkpointing_disable()
    write_status("evaluating_adapter", approved=approved, eligible=len(examples), steps=len(prepared))
    after = evaluate(model, tokenizer, dataset, holdout)
    report = {"version": version, "approved": approved, "eligible": len(examples), "steps": len(prepared),
              "loss": round(sum(losses) / len(losses), 4), "before": before, "after": after,
              "source_signature": source_signature}
    destination = ROOT / "adapters" / version
    destination.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="adapter-", dir=destination.parent) as temp:
        path = Path(temp)
        model.save_pretrained(path, safe_serialization=True)
        (path / "report.json").write_text(encode(report), encoding="utf-8")
        path.rename(destination)
    write_status("completed", **report)
    return report


def run():
    ROOT.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(max(1, int(os.environ.get("CAIFE_QWEN_CPU_THREADS", "4"))))
    torch.set_num_interop_threads(1)
    previous = None
    while True:
        try:
            busy, rows, signature = read_approvals()
            if not busy and signature != previous:
                write_status("preparing", approved=len(rows))
                dataset = Dataset()
                examples = dataset.build(rows)
                if len(examples) < MIN_APPROVALS:
                    write_status("waiting", approved=len(rows), eligible=len(examples), minimum=MIN_APPROVALS)
                else:
                    version = hashlib.sha256(encode([MODEL, SYSTEM, MAX_STEPS, examples]).encode()).hexdigest()[:20]
                    path = ROOT / "adapters" / version / "report.json"
                    if path.is_file():
                        write_status("completed", **json.loads(path.read_text(encoding="utf-8")))
                    else:
                        train(version, dataset, examples, len(rows), signature)
                        gc.collect()
                previous = signature
            elif busy and previous is None and not (ROOT / "status.json").exists():
                write_status("review_running")
            time.sleep(POLL_SECONDS)
        except Exception as error:
            log.exception("Qwen training interrupted")
            write_status("error", error=type(error).__name__)
            time.sleep(300)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run()
