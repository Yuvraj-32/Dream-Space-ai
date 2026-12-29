"""Trains backend/cad/linereader.py's network on the CPU.

    cd benchmark && python splits.py            which drawings may teach
    cd training && python line_reader_data.py   features of every tile
    python train_line_reader.py [--minutes 30] [--out file.npz] [--data fpc,own]

--data: fpc = FloorPlanCAD, own = our drawn plans (synthetic/plans_1000), or both.

A layer says a lot in one office's drawings and the opposite in the next (doors and windows on one layer,
windows on the furniture layer, no useful names). So in most rounds layers are mixed or their names hidden:
the network has to learn the shape of things as well. Without this it found 1 of 36 windows on our own plans.
"""
import argparse
import glob
import json
import os
import time

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as fn

from line_reader_data import DATA, OUT
from cad.linereader import CLASSES, K, WEIGHTS

WATCH = ("flat_2bhk", "office_small")      # designs of our drawn plans that never teach
BIG = 2500                 # a tile with more lines is cropped, so that a few huge ones don't take all the time


def load(tiles):
    out = []
    for t in tiles:
        path = os.path.join(DATA, t + ".npz")
        if os.path.isfile(path):
            with np.load(path) as z:
                out.append({k: torch.from_numpy(z[k].astype("i4") if k == "NB" else z[k]) for k in z.files})
    return out


def crop(d, rng):
    """The BIG lines closest (in steps from neighbour to neighbour) to a random one."""
    n = len(d["y"])
    NB, seen, front = d["NB"].numpy(), np.zeros(n, bool), np.array([rng.integers(n)])
    seen[front] = True
    while seen.sum() < BIG and len(front):
        front = np.unique(NB[front])
        front = front[~seen[front]]
        seen[front[:BIG - seen.sum()]] = True
    keep = np.flatnonzero(seen)
    at = np.full(n, -1)
    at[keep] = np.arange(len(keep))
    nb = at[NB[keep]]
    gone = nb < 0
    nb[gone] = np.repeat(np.arange(len(keep))[:, None], K, 1)[gone]
    E = d["E"][keep].clone()
    E[torch.from_numpy(gone)] = torch.tensor([3., 0, 0, 0, 0, 0], dtype=E.dtype)
    ids = d["ids"][keep].long()
    return {"X": d["X"][keep], "NB": torch.from_numpy(nb), "E": E, "ids": ids, "y": d["y"][keep], "L": d["L"][keep], "roles": d["roles"]}


def mix(ids, roles, rng):
    """Another office's layers: some or all of them merged, their names perhaps useless."""
    roles, n, dice = roles.clone(), len(roles), rng.random()
    if dice < .2:                                       # everything on one layer
        return torch.zeros_like(ids), torch.full((1,), 4)
    if dice < .6 and n > 1:                             # a few merged, under the name of one of them
        to = rng.integers(0, max(1, rng.integers(1, n + 1)), n)
        first = np.array([rng.choice(np.flatnonzero(to == k)) if (to == k).any() else 0 for k in range(to.max() + 1)])
        ids, roles = torch.from_numpy(to)[ids], roles[torch.from_numpy(first)]
    if rng.random() < .4:
        roles = torch.full_like(roles, 4)
    return ids, roles


def mlp(a, b):
    return nn.Sequential(nn.Linear(a, b), nn.LayerNorm(b), nn.ReLU(), nn.Linear(b, b))


class Net(nn.Module):
    """The same sums as linereader.read()."""

    def __init__(self, mu, sd, em, es, h=56, layers=4):
        super().__init__()
        for k, v in dict(mu=mu, sd=sd, em=em, es=es).items():
            self.register_buffer(k, v)
        self.i = mlp(len(mu), h)
        self.m = nn.ModuleList(mlp(2 * h + len(em), h) for _ in range(layers))
        self.u = nn.ModuleList(mlp(4 * h, h) for _ in range(layers))
        self.o = nn.Linear(h, len(CLASSES))

    def forward(self, X, NB, E, ids):
        h = self.i((X - self.mu) / self.sd)
        E = (torch.cat([E, (ids[NB] == ids[:, None])[..., None].float()], -1) - self.em) / self.es
        k = int(ids.max()) + 1
        count = torch.bincount(ids, minlength=k).clamp(min=1)[:, None].float()
        for m, u in zip(self.m, self.u):
            z = m(torch.cat([h[NB], h[:, None].expand(-1, K, -1), E], -1))
            g = torch.zeros(k, h.shape[1]).index_add(0, ids, h) / count
            h = h + u(torch.cat([h, z.amax(1), z.mean(1), g[ids]], -1))
        return self.o(h)


def batch(data, rng=None):
    X, NB, E, I, Y, L, a, b = [], [], [], [], [], [], 0, 0
    for d in data:
        if rng is not None and len(d["y"]) > BIG:
            d = crop(d, rng)
        ids, roles = d["ids"].long(), d["roles"].long()
        if rng is not None:
            ids, roles = mix(ids, roles, rng)
        X.append(torch.cat([d["X"].float(), fn.one_hot(roles, 5).float()[ids]], 1))
        NB.append(d["NB"].long() + a)
        E.append(d["E"].float())
        I.append(ids + b)
        Y.append(d["y"].long())
        L.append(d["L"])
        a += len(ids)
        b += len(roles)
    return torch.cat(X), torch.cat(NB), torch.cat(E), torch.cat(I), torch.cat(Y), torch.cat(L)


def judge(net, data, rng=None):
    """{class: (found %, correct %)} by line length; with rng, on mixed layers."""
    net.eval()
    c = torch.zeros(4, 4, dtype=torch.double)
    with torch.no_grad():
        for d in data:
            X, NB, E, I, Y, L = batch([d], rng)
            c.view(-1).index_add_(0, Y * 4 + net(X, NB, E, I).argmax(1), L.double())
    return {n: (round(100 * float(c[i, i] / c[i].sum()), 1), round(100 * float(c[i, i] / c[:, i].sum().clamp(min=1e-9)), 1))
            for i, n in enumerate(CLASSES) if i}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=30)
    ap.add_argument("--out", default=WEIGHTS)
    ap.add_argument("--threads", type=int, default=6)
    ap.add_argument("--data", default="fpc")
    a = ap.parse_args()
    torch.manual_seed(0)
    torch.set_num_threads(a.threads)
    rng = np.random.default_rng(0)
    with open(os.path.join(OUT, "splits.json"), encoding="utf-8") as f:
        splits = json.load(f)
    own = sorted(os.path.basename(f)[:-4] for f in glob.glob(os.path.join(DATA, "own_*.npz")))
    seen = {"fpc": splits["train"], "own": [t for t in own if not t[4:-4] in WATCH]}
    train = load([t for k in a.data.split(",") for t in seen[k]])
    tune, watch = load(splits["tune"]), load([t for t in own if t[4:-4] in WATCH])
    X, _, E, _, _, _ = batch([d for d in train[::12] if len(d["y"]) <= BIG], rng)
    E = E.reshape(-1, 6)
    net = Net(X.mean(0), X.std(0) + .05, torch.cat([E.mean(0), torch.tensor([.5])]), torch.cat([E.std(0) + .05, torch.tensor([.5])]))
    opt = torch.optim.AdamW(net.parameters(), 3e-3, weight_decay=1e-2)
    weight = torch.tensor([1., 1., 2., 2.])
    start, total, step, epoch, done = time.time(), a.minutes * 60, 0, 0, 0.0
    print(len(train), "tiles teach,", len(tune), "to watch;", sum(p.numel() for p in net.parameters()), "weights", flush=True)
    if a.data != "fpc":
        print(sum(t in seen["own"] for t in own), "of them our own drawn plans,", len(watch), "of those to watch", flush=True)
    while done < 1:
        net.train()
        order = rng.permutation(len(train))
        for k in range(0, len(order), 8):
            done = (time.time() - start) / total
            if done >= 1:
                break
            for g in opt.param_groups:
                g["lr"] = 3e-3 * min(1, step / 80) * (.02 + .49 * (1 + np.cos(np.pi * done)))
            X, NB, E, I, Y, L = batch([train[i] for i in order[k:k + 8]], rng)
            w = (torch.log1p(L) + .1) * weight[Y]
            loss = (fn.cross_entropy(net(X, NB, E, I), Y, reduction="none", label_smoothing=.02) * w).sum() / w.sum()
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 1)
            opt.step()
            step += 1
        epoch += 1
        print(epoch, f"{(time.time() - start) / 60:.1f} min", judge(net, tune), judge(net, watch) if watch else "", flush=True)
    print("layers mixed:", judge(net, tune, np.random.default_rng(1)), judge(net, watch, np.random.default_rng(1)) if watch else "")
    np.savez_compressed(a.out, **{k: v.numpy().astype("f4" if k in ("mu", "sd", "em", "es") else "f2") for k, v in net.state_dict().items()})
    print("saved", a.out)


if __name__ == "__main__":
    main()
