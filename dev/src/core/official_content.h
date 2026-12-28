#pragma once
#include <filesystem>
namespace pvz::official_content {
// Selected once on the application thread, before any AI cache can be populated.
inline std::filesystem::path policy,ranked;
}
