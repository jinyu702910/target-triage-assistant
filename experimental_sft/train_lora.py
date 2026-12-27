# -*- coding: utf-8 -*-
"""LoRA SFT 训练脚本（transformers + peft，CPU 可冒烟）。

理论要点（写给零基础读者）：
- 全量微调要更新基座模型的全部参数（0.5B 模型 = 5 亿个），显存/算力门槛高；
- LoRA（Low-Rank Adaptation）冻结基座权重 W，在每一层注意力投影旁并联一个
  低秩分解 ΔW = B·A（A: r×d，B: d×r，秩 r≪d），只训练 A、B 两个小矩阵。
  参数量从 d² 降到 2·d·r（r=8 时约 1-2%），一张消费级显卡甚至 CPU 冒烟即可验证；
- 训练目标 = 因果语言建模损失：对 assistant 段的 token 计算交叉熵，
  L = -Σ log P(x_t | x_<t)；loss 稳定下降即「管道通了」的工程信号。
- 诚实口径：本轮未运行此脚本，未验证训练性能；
  有效模型需在 GPU 上全量训练（见 RUNBOOK 注释），冒烟产物不作为可用模型交付。

用法：
  python experimental_sft/train_lora.py --smoke          # CPU 冒烟：20 步，验证 loss 下降
  python experimental_sft/train_lora.py --epochs 3       # GPU 全量（需 CUDA，见 RUNBOOK）

RUNBOOK（远程 GPU 全量训练）：
  1. 准备 1 张 ≥16GB 显存的 GPU（如 A10/4090），安装相同依赖；
  2. export HF_ENDPOINT=https://hf-mirror.com（或直连 HuggingFace）；
  3. python experimental_sft/build_dataset.py && python experimental_sft/train_lora.py --epochs 3 --batch_size 8；
  4. 产物在 experimental_sft/ckpt/（LoRA adapter，仅数十 MB）；合并部署：
     peft.PeftModel + merge_and_unload() 后随 vLLM/Transformers 加载；
  5. 验收：另行实现固定证据下的模型推理和盲测；当前 evaluate_v2.py 不评估微调模型，
     引用行为与拒答行为不劣于模板基线方可上线。
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

BASE_MODEL = "Qwen/Qwen2.5-0.5B-Instruct"   # 小基座：CPU 可冒烟，中文指令对齐
DATA = Path(__file__).resolve().parent / "data" / "sft_train.jsonl"
CKPT = Path(__file__).resolve().parent / "ckpt"


def load_samples():
    return [json.loads(line) for line in
            DATA.read_text(encoding="utf-8").splitlines() if line.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true", help="CPU 冒烟：20 步验证 loss 下降")
    ap.add_argument("--epochs", type=int, default=1)
    ap.add_argument("--batch_size", type=int, default=2)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--max_len", type=int, default=640)
    args = ap.parse_args()

    import torch
    from datasets import Dataset
    from peft import LoraConfig, get_peft_model
    from transformers import (AutoModelForCausalLM, AutoTokenizer, Trainer,
                              TrainingArguments)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"device = {device}（{'GPU 全量模式' if device == 'cuda' else 'CPU 冒烟模式'}）")

    tok = AutoTokenizer.from_pretrained(BASE_MODEL)
    model = AutoModelForCausalLM.from_pretrained(
        BASE_MODEL, dtype=torch.float32)   # CPU 不支持 bf16，用 fp32

    # LoRA 配置：作用于注意力与 MLP 投影，秩 r=8，alpha=16（缩放 = alpha/r = 2）
    lora = LoraConfig(r=8, lora_alpha=16, lora_dropout=0.05, bias="none",
                      task_type="CAUSAL_LM",
                      target_modules=["q_proj", "k_proj", "v_proj", "o_proj",
                                      "gate_proj", "up_proj", "down_proj"])
    model = get_peft_model(model, lora)
    model.print_trainable_parameters()

    # 数据：chat template 渲染后只对 assistant 段算 loss（labels 掩码 prompt 段）
    def encode(sample):
        msgs = sample["messages"]
        prompt = tok.apply_chat_template(msgs[:-1], tokenize=False,
                                         add_generation_prompt=True)
        full = prompt + msgs[-1]["content"] + tok.eos_token
        p_ids = tok(prompt, add_special_tokens=False)["input_ids"]
        f_ids = tok(full, add_special_tokens=False,
                    truncation=True, max_length=args.max_len)["input_ids"]
        labels = [-100] * len(p_ids) + f_ids[len(p_ids):]
        return {"input_ids": f_ids, "labels": labels[:len(f_ids)]}

    ds = Dataset.from_list(load_samples()).map(encode, remove_columns=["messages"])

    def collate(batch):
        maxlen = max(len(b["input_ids"]) for b in batch)
        pad = tok.pad_token_id or tok.eos_token_id
        input_ids, labels, attn = [], [], []
        for b in batch:
            n = maxlen - len(b["input_ids"])
            input_ids.append(b["input_ids"] + [pad] * n)
            labels.append(b["labels"] + [-100] * n)
            attn.append([1] * len(b["input_ids"]) + [0] * n)
        return {"input_ids": torch.tensor(input_ids),
                "labels": torch.tensor(labels),
                "attention_mask": torch.tensor(attn)}

    steps = 12 if args.smoke else None
    targs = TrainingArguments(
        output_dir=str(CKPT),
        per_device_train_batch_size=args.batch_size,
        gradient_accumulation_steps=1,
        max_steps=steps if steps else -1,
        num_train_epochs=1 if args.smoke else args.epochs,
        learning_rate=args.lr,
        logging_steps=2 if args.smoke else 20,
        save_strategy="no" if args.smoke else "epoch",
        report_to=[],
        use_cpu=(device == "cpu"),
        seed=42,
    )
    trainer = Trainer(model=model, args=targs, train_dataset=ds,
                      data_collator=collate)
    logs = []
    trainer.train()

    # 用 Trainer 内置 log_history 做冒烟判定（比自定义回调更不易踩签名坑）
    hist = [h for h in trainer.state.log_history if "loss" in h]
    logs = [(h["step"], h["loss"]) for h in hist]
    print("\nloss 轨迹:", " → ".join(f"{l:.3f}" for _, l in logs))
    if args.smoke:
        ok = len(logs) >= 2 and logs[-1][1] < logs[0][1]
        print(f"冒烟判定: {'PASS（loss 下降，管道通了）' if ok else 'FAIL'}")
        print("注意：冒烟≠已训练模型；有效模型需 GPU 全量训练（见脚本头 RUNBOOK）。")
        sys.exit(0 if ok else 1)
    else:
        model.save_pretrained(CKPT)
        tok.save_pretrained(CKPT)
        print(f"LoRA adapter 已保存: {CKPT}")


if __name__ == "__main__":
    main()
