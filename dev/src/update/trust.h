#pragma once
#include <cstdint>
namespace pvz::update84 {
// Set these in a reviewed bootstrap build. No runtime key, host or channel overrides.
// Empty pin keeps the source tree offline, including in developer builds.
inline constexpr char root_modulus[] = "";
inline constexpr char channel[] = "preview";
inline constexpr int64_t sequence_floor = 0;
inline constexpr char origin[] = "https://github.com/ruojimy/PVZ-Rouge-PvP/releases/";
#ifdef _WIN32
inline constexpr char platform[] = "windows", abi[] = "x64";
#elif defined(__ANDROID__) && defined(__aarch64__)
inline constexpr char platform[] = "android", abi[] = "arm64-v8a";
#else
inline constexpr char platform[] = "unsupported", abi[] = "unsupported";
#endif
}
