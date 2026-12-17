#pragma once
#include <string>
namespace pvz {
int network_snapshot_compression_level();
std::string snapshot_compress(const std::string& input, int level);
}
