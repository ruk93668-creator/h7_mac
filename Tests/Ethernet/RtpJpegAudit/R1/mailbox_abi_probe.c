/* Compile-only proof for the proposed private envelope using actual target headers. */
#include "service_mailbox.h"
#include <stddef.h>
#include <stdint.h>

typedef struct
{
    uint8_t version, size, address_mode, service_mode;
    uint32_t peer_ipv4;
    uint16_t peer_port;
    uint8_t profile;
    uint8_t reserved[5];
} R1ConfigProbe_t;

typedef struct
{
    uint32_t command_id, operation, argument, requester;
    R1ConfigProbe_t config;
} R1EnvelopeProbe_t;

typedef struct
{
    uint8_t first;
    R1EnvelopeProbe_t value;
} R1EnvelopeAlignProbe_t;

#define R1_ASSERT(name, condition) typedef char name[(condition) ? 1 : -1]
R1_ASSERT(R1ConfigSize, sizeof(R1ConfigProbe_t) == 16U);
R1_ASSERT(R1Ipv4Offset, offsetof(R1ConfigProbe_t, peer_ipv4) == 4U);
R1_ASSERT(R1PortOffset, offsetof(R1ConfigProbe_t, peer_port) == 8U);
R1_ASSERT(R1ProfileOffset, offsetof(R1ConfigProbe_t, profile) == 10U);
R1_ASSERT(R1ReservedOffset, offsetof(R1ConfigProbe_t, reserved) == 11U);
R1_ASSERT(R1CommandSize, sizeof(R1EnvelopeProbe_t) == 32U);
R1_ASSERT(R1RequesterOffset, offsetof(R1EnvelopeProbe_t, requester) == 12U);
R1_ASSERT(R1ConfigOffset, offsetof(R1EnvelopeProbe_t, config) == 16U);
R1_ASSERT(R1CommandAlignment, offsetof(R1EnvelopeAlignProbe_t, value) == 4U);
R1_ASSERT(R1LegacyCommandSize, sizeof(AppV3ServiceCommand_t) == 16U);
R1_ASSERT(R1CommandFits, sizeof(R1EnvelopeProbe_t) <= sizeof(AppMessage_t));
R1_ASSERT(R1Depth, APP_V3_SERVICE_DEPTH == 4U);

/* Inspect the compile-only listing for the message and frame sizes as built. */
const uint32_t g_r1_probe_sizes[] =
{
    sizeof(AppMessage_t), sizeof(CameraFrame_t), sizeof(AppV3ServiceCommand_t),
    sizeof(R1EnvelopeProbe_t), sizeof(R1ConfigProbe_t)
};
