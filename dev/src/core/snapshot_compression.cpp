#include "core/snapshot_compression.h"
#include <cstdlib>
#include <string_view>
#include "core/value.h"
#define Z_PREFIX
#include "zlib-1.3.2-compress/zlib.h"
#include <limits>
namespace pvz {
int network_snapshot_compression_level() {
    static const int level = [] {
        const char* value = std::getenv("PVP_SNAPSHOT_ZLIB_LEVEL");
        return value && std::string_view(value) == "5" ? 5 : 4;
    }();
    return level;
}

std::string snapshot_compress(const std::string& input, int level) {
    if(input.size()>std::numeric_limits<uLong>::max())throw PyError("OverflowError","zlib input too large");
    uLongf size=compressBound(uLong(input.size()));std::string output(size,'\0');
    int error=compress2(reinterpret_cast<Bytef*>(output.data()),&size,
        reinterpret_cast<const Bytef*>(input.data()),uLong(input.size()),level);
    if(error==Z_MEM_ERROR)throw PyError("MemoryError","zlib compression allocation failed");
    if(error!=Z_OK)throw PyError("ValueError","zlib compression failed: "+std::to_string(error));
    output.resize(size);return output;
}
}
