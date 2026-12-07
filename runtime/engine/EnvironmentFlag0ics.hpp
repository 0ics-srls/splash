#pragma once

#include <stdexcept>
#include <string>
#include <string_view>

namespace splash::engine {

// 0ics: one reader for every SPLASH_0ICS_* switch of the engine. Unset (nullptr) or "0" is off, "1" is on; any other
// value is an error naming the switch, so that a mistyped value never runs as off.
[[nodiscard]] inline bool environmentFlag(const char *name, const char *value) {
  if (value == nullptr || std::string_view(value) == "0")
    return false;
  if (std::string_view(value) == "1")
    return true;
  throw std::invalid_argument(std::string(name) + " is \"" + value + "\": it takes 0 (off) or 1 (on)");
}

} // namespace splash::engine
