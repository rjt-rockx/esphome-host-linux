#pragma once

#include "web_server_host.h"

#ifdef USE_WEBSERVER
namespace esphome::web_server_base {
using web_server_idf::AsyncStreamResponse;
using StreamIovec = ::iovec;
using StreamIntakeGuard = LockGuard;
}  // namespace esphome::web_server_base
#endif
