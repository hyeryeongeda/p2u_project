#!/usr/bin/env python
"""train_vector_clf.py — small transformer classifier on entity-token sequences."""
from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset


class VectorClassifier(nn.Module):
    def __init__(self, n_classes, max_len, feature_dim,
                 d_model=128, n_heads=4, n_layers=4, dropout=0.1):
        super().__init__()
        self.input_proj = nn.Linear(feature_dim, d_model)
        self.pos_emb = nn.Parameter(torch.zeros(1, max_len, d_model))
        self.cls_token = nn.Parameter(torch.zeros(1, 1, d_model))
        nn.init.trunc_normal_(self.cls_token, std=0.02)
        nn.init.trunc_normal_(self.pos_emb, std=0.02)
        enc = nn.TransformerEncoderLayer(d_model, n_heads, d_model * 4,
                                         dropout=dropout, batch_first=True,
                                         norm_first=True)
        self.encoder = nn.TransformerEncoder(enc, n_layers)
        self.head = nn.Sequential(
            nn.LayerNorm(d_model),
            nn.Linear(d_model, n_classes),
        )

    def forward(self, x):
        # x: (B, L, F)
        B = x.shape[0]
        h = self.input_proj(x) + self.pos_emb[:, :x.shape[1]]
        cls = self.cls_token.expand(B, -1, -1)
        h = torch.cat([cls, h], dim=1)
        # PAD mask: pad-type one-hot is index 4
        pad_mask = (x[..., 4] > 0.5)  # (B, L) True where pad
        cls_pad = torch.zeros(B, 1, dtype=torch.bool, device=x.device)
        full_mask = torch.cat([cls_pad, pad_mask], dim=1)
        h = self.encoder(h, src_key_padding_mask=full_mask)
        return self.head(h[:, 0])  # take CLS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path,
                    default=Path("/home/j-k14s306/MJ-AI/datasets/v24_vec"))
    ap.add_argument("--out", type=Path,
                    default=Path("/home/j-k14s306/MJ-AI/runs/v24_vecclf"))
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--batch", type=int, default=512)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--device", type=str, default="cuda:1")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    args.out.mkdir(parents=True, exist_ok=True)

    X_train = np.load(args.data / "X_train.npy")
    y_train = np.load(args.data / "y_train.npy")
    X_val = np.load(args.data / "X_val.npy")
    y_val = np.load(args.data / "y_val.npy")
    val_src = np.load(args.data / "val_src.npy")
    classes = (args.data / "classes.txt").read_text(encoding="utf-8").strip().splitlines()

    print(f"X_train {X_train.shape} | X_val {X_val.shape} | classes {len(classes)}")

    # train/in-distribution val split (10% of train as held-out synth val)
    rng = np.random.RandomState(args.seed)
    perm = rng.permutation(len(X_train))
    n_val_synth = max(1, int(len(X_train) * 0.05))
    synth_val_idx = perm[:n_val_synth]
    train_idx = perm[n_val_synth:]

    Xtr, ytr = X_train[train_idx], y_train[train_idx]
    Xsv, ysv = X_train[synth_val_idx], y_train[synth_val_idx]

    train_ds = TensorDataset(torch.from_numpy(Xtr), torch.from_numpy(ytr))
    synth_val_ds = TensorDataset(torch.from_numpy(Xsv), torch.from_numpy(ysv))
    real_val_ds = TensorDataset(torch.from_numpy(X_val), torch.from_numpy(y_val))

    train_dl = DataLoader(train_ds, batch_size=args.batch, shuffle=True,
                          num_workers=4, drop_last=True, pin_memory=True)
    synth_val_dl = DataLoader(synth_val_ds, batch_size=args.batch, shuffle=False,
                              num_workers=2, pin_memory=True)
    real_val_dl = DataLoader(real_val_ds, batch_size=args.batch, shuffle=False,
                             num_workers=2, pin_memory=True)

    device = torch.device(args.device)
    model = VectorClassifier(len(classes), X_train.shape[1], X_train.shape[2]).to(device)
    print(f"params: {sum(p.numel() for p in model.parameters()):,}")

    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=args.epochs)
    crit = nn.CrossEntropyLoss()

    best_real_acc = 0.0
    history = []

    @torch.no_grad()
    def evaluate(dl, src=None):
        model.eval()
        correct = 0
        total = 0
        per_src = {}
        for X, y in dl:
            X = X.to(device, non_blocking=True)
            y = y.to(device, non_blocking=True)
            logit = model(X)
            pred = logit.argmax(-1)
            correct += (pred == y).sum().item()
            total += y.size(0)
        acc = correct / total if total else 0.0
        return acc

    @torch.no_grad()
    def evaluate_real_per_src(X_val, y_val, val_src):
        model.eval()
        Xt = torch.from_numpy(X_val).to(device)
        yt = torch.from_numpy(y_val).to(device)
        logit = model(Xt)
        pred = logit.argmax(-1)
        per_src = {}
        for s in ["D1", "D2", "D3"]:
            mask = val_src == s
            if mask.sum() == 0:
                continue
            cor = (pred[mask] == yt[mask]).sum().item()
            per_src[s] = (cor, int(mask.sum()), cor / int(mask.sum()))
        all_acc = (pred == yt).float().mean().item()
        return all_acc, per_src

    for epoch in range(args.epochs):
        model.train()
        t0 = time.time()
        losses = []
        for X, y in train_dl:
            X = X.to(device, non_blocking=True)
            y = y.to(device, non_blocking=True)
            logit = model(X)
            loss = crit(logit, y)
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            losses.append(loss.item())
        sched.step()

        synth_val_acc = evaluate(synth_val_dl)
        real_acc, real_per_src = evaluate_real_per_src(X_val, y_val, val_src)
        train_loss = float(np.mean(losses))
        dur = time.time() - t0
        line = (f"epoch {epoch+1:3d}/{args.epochs}  loss {train_loss:.4f}  "
                f"synth_val {synth_val_acc:.4f}  real_acc {real_acc:.4f}  "
                f"D1 {real_per_src.get('D1', (0,0,0))[2]:.3f}  "
                f"D2 {real_per_src.get('D2', (0,0,0))[2]:.3f}  "
                f"D3 {real_per_src.get('D3', (0,0,0))[2]:.3f}  "
                f"({dur:.1f}s)")
        print(line)
        history.append({
            "epoch": epoch + 1, "loss": train_loss,
            "synth_val_acc": synth_val_acc, "real_acc": real_acc,
            "real_per_src": {k: v[2] for k, v in real_per_src.items()},
        })

        if real_acc > best_real_acc:
            best_real_acc = real_acc
            torch.save({
                "model_state": model.state_dict(),
                "classes": classes,
                "max_len": X_train.shape[1],
                "feature_dim": X_train.shape[2],
                "epoch": epoch + 1,
                "real_acc": real_acc,
                "real_per_src": real_per_src,
            }, args.out / "best.pt")

    json.dump({"history": history, "best_real_acc": best_real_acc,
               "classes": classes},
              open(args.out / "history.json", "w"), indent=2)
    print(f"\nbest real_acc: {best_real_acc:.4f}")
    print(f"saved to {args.out / 'best.pt'}")


if __name__ == "__main__":
    main()
