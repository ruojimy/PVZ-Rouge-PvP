#pragma once

#include "sim/pvp/pvprt.h"

namespace pvz::lobby_snapshots {

bool enabled_for(const V& room);
V fingerprint(const V& snapshot);
bool already_sent(const V& state, const V& peer, const V& fingerprint);
void sent(const V& state, const V& peer, const V& fingerprint);
void forget(const V& state, const V& peer = V::none());

}
