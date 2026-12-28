"""Rule-version-aware value teachers and the production ranked-draft MLP."""

from __future__ import annotations

import math
from copy import deepcopy

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F


class ValueNet(nn.Module):
    def __init__(self, attributes, architecture="deepsets", width=64, plant_aux=False):
        super().__init__()
        self.register_buffer("attributes", torch.as_tensor(attributes))
        self.embedding = nn.Embedding(attributes.shape[1], 16)
        self.version = nn.Embedding(attributes.shape[0], 8)
        self.encode = nn.ModuleList([
            nn.Sequential(nn.Linear(attributes.shape[2] + 16, width), nn.GELU(), nn.Linear(width, width))
            for _ in range(2)
        ])
        self.architecture = architecture
        if architecture == "set_transformer":
            self.seat = nn.Parameter(torch.zeros(2, width))
            layer = nn.TransformerEncoderLayer(width, 4, 2 * width, dropout=0.1,
                                               activation="gelu", batch_first=True, norm_first=True)
            self.attention = nn.TransformerEncoder(layer, num_layers=2, enable_nested_tensor=False)
        self.deck = nn.ModuleList([nn.Sequential(nn.GELU(), nn.Linear(width, width), nn.GELU()) for _ in range(2)])
        self.head = nn.Sequential(nn.Linear(3 * width + 8, width), nn.GELU(), nn.Dropout(0.1), nn.Linear(width, 3))
        aux_width = 3 if plant_aux == "functional" else 2
        self.plant_aux = nn.Sequential(nn.Linear(3 * width + 8, width), nn.GELU(), nn.Linear(width, aux_width)) if plant_aux else None

    def forward(self, decks, version, with_aux=False):
        decks = decks.long()
        version = version.long()
        attr = self.attributes[version[:, None, None], decks]
        emb = self.embedding(decks)
        if self.training:
            emb = F.dropout(emb, p=0.10, training=True)
        card = torch.cat([attr, emb], dim=-1)
        tokens = torch.stack([self.encode[s](card[:, s]) for s in range(2)], dim=1)
        if self.architecture == "set_transformer":
            tokens = self.attention((tokens + self.seat[None, :, None]).flatten(1, 2))
            tokens = tokens.reshape(len(decks), 2, 7, -1)
        p, z = (self.deck[s](tokens[:, s].sum(1)) for s in range(2))
        features = torch.cat([p, z, p * z, self.version(version)], dim=-1)
        outcome = self.head(features)
        return (outcome, self.plant_aux(features)) if with_aux else outcome


def as_layer(layer, activation):
    return {
        "weights": layer.weight.detach().cpu().float().tolist(),
        "bias": layer.bias.detach().cpu().float().tolist(),
        "activation": activation,
    }


def legacy_layer(source, activation):
    return {"weights": source["weights"], "bias": source["bias"], "activation": activation}


def single_layer(source):
    if "layers" not in source:
        return source
    if len(source["layers"]) != 1:
        raise ValueError("Draft initialization requires a single-layer anchor")
    return source["layers"][0]


def convert_anchor(base, mode="prior24_cov"):
    converted = deepcopy(base)
    converted["format"] = "pvz-ranked-fast-draft-2"
    converted["schema_version"] = 2
    converted["shortlist_mode"] = mode
    converted["shortlist_k"] = 24
    converted["temperature"] = 0
    converted["top_k"] = 0
    for side in ("plant", "zombie"):
        head = converted[side]
        head["shortlist_mode"] = mode
        head["shortlist_k"] = 24
        head["temperature"] = 0
        head["top_k"] = 0
        for name, act in (("context", "gelu"), ("score", "gelu"), ("output", "linear")):
            if "layers" not in head[name]:
                head[name] = {"layers": [legacy_layer(head[name], act)]}
    return converted


class DraftHead(nn.Module):
    """Exactly the C++ 4-pool/11-flag public-state representation."""

    def __init__(self, base, width=96, depth=1):
        super().__init__()
        self.n = len(base["cards"]) - 1
        old = len(base["cards"][0])
        if width < old or depth not in (1, 2):
            raise ValueError("Unsupported draft width/depth")
        self.width = width
        self.cards = nn.Parameter(torch.randn(self.n + 1, width) * 0.01)
        self.context = nn.ModuleList([nn.Linear(4 * width + 11, width)] + [nn.Linear(width, width) for _ in range(depth - 1)])
        self.score = nn.ModuleList([nn.Linear(2 * width, width)] + [nn.Linear(width, width) for _ in range(depth - 1)])
        self.output = nn.Linear(width, 1)
        with torch.no_grad():
            self.cards[:, :old].copy_(torch.tensor(base["cards"]))
            wc = self.context[0]
            ws = self.score[0]
            wc.weight[:old].zero_()
            ws.weight[:old].zero_()
            base_context = single_layer(base["context"])
            base_score = single_layer(base["score"])
            base_output = single_layer(base["output"])
            context = torch.tensor(base_context["weights"])
            score = torch.tensor(base_score["weights"])
            for group in range(4):
                wc.weight[:old, group * width:group * width + old].copy_(context[:, group * old:(group + 1) * old])
            wc.weight[:old, 4 * width:].copy_(context[:, 4 * old:])
            wc.bias[:old].copy_(torch.tensor(base_context["bias"]))
            ws.weight[:old, :old].copy_(score[:, :old])
            ws.weight[:old, width:width + old].copy_(score[:, old:])
            ws.bias[:old].copy_(torch.tensor(base_score["bias"]))
            self.output.weight.zero_()
            self.output.weight[:, :old].copy_(torch.tensor(base_output["weights"]))
            self.output.bias.copy_(torch.tensor(base_output["bias"]))
            for layer in [*self.context[1:], *self.score[1:]]:
                nn.init.eye_(layer.weight)
                nn.init.zeros_(layer.bias)

    def forward(self, pools, flags, candidates):
        cards_pad = torch.cat([self.cards, self.cards.new_zeros(1, self.width)], 0)
        state = torch.cat([cards_pad[pools.long()].sum(2).flatten(1), flags], 1)
        for layer in self.context:
            state = F.gelu(layer(state))
        # Factor the first candidate layer to avoid allocating a repeated context
        # tensor for every offered card.
        first = self.score[0]
        ctx = F.linear(state, first.weight[:, :self.width], first.bias)
        card = F.linear(self.cards, first.weight[:, self.width:])
        out = F.gelu(ctx[:, None] + card[candidates.long()])
        for layer in self.score[1:]:
            out = F.gelu(layer(out))
        return self.output(out).squeeze(-1)

    def export(self, anchor, mode):
        return {
            "cards": self.cards.detach().cpu().float().tolist(),
            "prior": anchor["prior"],
            "coverage": anchor["coverage"],
            "shortlist_mode": mode,
            "shortlist_k": 24,
            "temperature": 0,
            "top_k": 0,
            "context": {"layers": [as_layer(layer, "gelu") for layer in self.context]},
            "score": {"layers": [as_layer(layer, "gelu") for layer in self.score]},
            "output": {"layers": [as_layer(self.output, "linear")]},
        }


def export_forward(head, pools, flags, candidates):
    """Independent FP32 interpreter for serialized layer layouts."""
    cards = np.asarray(head["cards"], dtype=np.float32)
    cards_with_padding = np.concatenate([cards, np.zeros((1, cards.shape[1]), dtype=np.float32)])
    state = np.concatenate([cards_with_padding[pools].sum(2).reshape(len(pools), -1), flags], 1)

    def forward(x, layers):
        for layer in layers:
            x = x @ np.asarray(layer["weights"], dtype=np.float32).T + np.asarray(layer["bias"], dtype=np.float32)
            if layer["activation"] == "gelu":
                x = (0.5 * x * (1.0 + np.vectorize(math.erf, otypes=[np.float32])(x / np.sqrt(2.0)))).astype(np.float32)
            elif layer["activation"] != "linear":
                raise ValueError(f"Unrecognized export activation {layer['activation']}")
        return x

    ctx = forward(state, head["context"]["layers"])
    card = cards[candidates]
    pair = np.concatenate([np.broadcast_to(ctx[:, None, :], (*card.shape[:2], ctx.shape[-1])), card], axis=-1)
    score = forward(pair, head["score"]["layers"])
    return forward(score, head["output"]["layers"]).squeeze(-1)
