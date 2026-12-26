#pragma once
#include "sticky_imu.h"
#include <cstdint>

constexpr size_t kPage = 800 * 480 / 4;
constexpr size_t kPair = kPage * 2;
struct Credentials {
    uint8_t ssid[32];
    uint8_t password[64];
    uint8_t key[32];
};

void gesture(int x, int y, int end_x, int end_y, uint32_t held_ms);
void orient(StickyImuOrientation orientation);
void accept_frame(const uint8_t *pair, uint32_t crc);
int battery_percent();
void start_network();
void provision(const Credentials &credentials);
bool wifi_control(char command);
bool wifi_online();
uint32_t frame_crc();
int rotation();

void accept_timed_frame(const uint8_t *, uint32_t, uint32_t, uint32_t, bool);
