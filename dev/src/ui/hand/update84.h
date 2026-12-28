#pragma once
#include "sim/pvp/pvprt.h"
namespace pvz::update84 {
bool startup();
void apply_text();
void home(const V& renderer);
void draw(const V& renderer);
bool action(const V& app,const V& input);
void stop();
void finish();
}
