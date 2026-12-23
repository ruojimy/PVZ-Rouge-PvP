#pragma once
#include "sim/typed/geometry.h"
#include <limits>

namespace pvz::typed72::magnet_rules {
constexpr double range_tiles = 9.;
constexpr double mushroom_ticks = 9000., gold_ticks = 6000.;
inline double range(bool empowered) {
    return empowered ? std::numeric_limits<double>::infinity() : range_tiles;
}
inline double distance(Point origin, Point target) {
    return std::abs(target.x - origin.x) + std::abs(target.y - origin.y);
}
} // namespace pvz::typed72::magnet_rules
