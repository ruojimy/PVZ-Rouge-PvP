#include "ui/hand/lobby_snapshots.h"

#include "sim/pvp/hand/native_marshal.h"

#include <cmath>
#include <cstdlib>

namespace pvz::lobby_snapshots {
namespace {
constexpr size_t max_fingerprint_bytes = 48 * 1024;
constexpr size_t max_recipients = 12;
}

bool enabled_for(const V& room) {
    // On by default since 12-15 (relay A/B 12-14: lobby/draft snapshots -56..-87%, no latency or memory
    // regression); PVP_LOBBY_SNAPSHOT_DEDUP=0 turns it off for comparisons.
    static const bool enabled = [] {
        const char* value = std::getenv("PVP_LOBBY_SNAPSHOT_DEDUP");
        return !(value && std::string_view(value) == "0");
    }();
    if (!enabled || getattr(room, SY("battle")).truthy()) return false;
    const V phase = getattr(room, SY("phase"));
    return phase == "config" || phase == "banning" || phase == "picking";
}

V fingerprint(const V& snapshot) {
    // Preserve the on-wire values. During comparison keep the two countdown
    // displays (whole seconds, and rounded seconds in the status text).
    try {
        const V comparable = py::dict_of(snapshot);
        py::pop(comparable, SV("map"), V::none());
        const V deadline = rd(snapshot, SV("deadline"));
        const V disconnect = rd(snapshot, SV("disconnect_remaining"));
        setitem(comparable, SV("deadline"), V(std::floor(deadline.num() * 2.)));
        if (!disconnect.is_none())
            setitem(comparable, SV("disconnect_remaining"), V(std::floor(disconnect.num())));
        const V encoded = py::native_marshal_dumps(Args{comparable});
        return encoded.str().size() <= max_fingerprint_bytes ? encoded : V::none();
    } catch (const PyError&) {
        return V::none();
    }
}

bool already_sent(const V& state, const V& peer, const V& fingerprint) {
    const V cache = py::m_get(state, SV("_lobby_snapshots_sent"));
    if (fingerprint.is_none() || cache.is_none()) return false;
    const V previous = py::m_get(cache, peer);
    return !previous.is_none() && previous.str() == fingerprint.str();
}

void sent(const V& state, const V& peer, const V& fingerprint) {
    if (fingerprint.is_none()) {
        forget(state, peer);
        return;
    }
    V cache = py::m_get(state, SV("_lobby_snapshots_sent"));
    if (cache.is_none()) {
        cache = V::dict();
        setitem(state, SV("_lobby_snapshots_sent"), cache);
    }
    if (cache.len() < max_recipients || cache.contains(peer))
        setitem(cache, peer, fingerprint);
}

void forget(const V& state, const V& peer) {
    if (state.t != V::DICT) return;
    const V cache = py::m_get(state, SV("_lobby_snapshots_sent"));
    if (cache.is_none()) return;
    if (peer.is_none()) {
        py::pop(state, SV("_lobby_snapshots_sent"), V::none());
    } else {
        py::pop(cache, peer, V::none());
    }
}

}
