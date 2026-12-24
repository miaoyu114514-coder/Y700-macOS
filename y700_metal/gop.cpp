// SPDX-License-Identifier: BSD-2-Clause-Patent
// TB322FU mode publication and selection for v0.15.0 NativeGopDisplay.o (28a584ff).
// Compiled freestanding for arm64e with zero C++ virtual calls (all IOKit calls are direct symbols).
#include <stdint.h>
#include "refresh_table.h"

namespace {

using IOReturn = int32_t;
constexpr IOReturn kIOReturnSuccess = 0;
constexpr IOReturn kIOReturnNoResources = static_cast<IOReturn>(0xe00002beu);
constexpr IOReturn kIOReturnBadArgument = static_cast<IOReturn>(0xe00002c2u);
constexpr IOReturn kIOReturnNotReady = static_cast<IOReturn>(0xe00002d8u);

// Verified NativeGopDisplay.o field offsets (macOS 27.3 ABI=2, build SHA-verified in display.py).
constexpr uintptr_t kOffDisplayWidth = 0x21b0u;          // uint32_t (IOMobileFramebufferLegacy)
constexpr uintptr_t kOffDisplayHeight = 0x21b4u;         // uint32_t
constexpr uintptr_t kOffRefreshHz = 0x23a0u;             // uint32_t fRefreshHz
constexpr uintptr_t kOffVideoWidth = 0x23d0u;            // uint64_t fVideo.v_width
constexpr uintptr_t kOffVideoHeight = 0x23d8u;           // uint64_t fVideo.v_height
constexpr uintptr_t kOffVblDue = 0x2940u;                // uint64_t fVBLDue
constexpr uintptr_t kOffDpuNightShift = 0x353du;         // bool fDpuNightShift
constexpr uintptr_t kOffPeriodWindowStart = 0x3608u;     // uint64_t fPeriodTracker.windowStart
constexpr uintptr_t kOffPeriodLastEdge = 0x3610u;        // uint64_t fPeriodTracker.lastEdge
constexpr uintptr_t kOffPeriodSteps = 0x3618u;           // uint32_t fPeriodTracker.steps
constexpr uintptr_t kOffPeriodAbs = 0x3620u;             // uint64_t fPeriodTracker.periodAbs
constexpr uintptr_t kOffCalibratedPeriodAbs = 0x3628u;   // uint64_t fCalibratedPeriodAbs
constexpr uintptr_t kOffLastVsyncNotifyAbs = 0x3630u;    // uint64_t fLastVsyncNotifyAbs

// IOAVElement offsets
constexpr uintptr_t kElementId = 16u;
constexpr uintptr_t kElementScore = 24u;

extern "C" {
void IOLog(const char *fmt, ...);
void nanoseconds_to_absolutetime(uint64_t ns, uint64_t *abs);

void *ioavTimingWithData(const void *data, uint32_t standardType, uint32_t timingStandard)
    __asm__("__ZN22IOAVVideoTimingElement8withDataEPK19IOAVVideoTimingData16IOAVStandardType23IOAVVideoTimingStandard");
void ioavTimingSetColorElements(void *timing, void *colors)
    __asm__("__ZN22IOAVVideoTimingElement16setColorElementsEP7OSArray");
bool osArraySetObject(void *arr, const void *obj)
    __asm__("__ZN7OSArray9setObjectEPK15OSMetaClassBase");
void osObjectRelease(void *obj)
    __asm__("__ZNK8OSObject7releaseEv");
bool ioRegSetPropNum(void *entry, const char *key, uint64_t value, unsigned bits)
    __asm__("__ZN15IORegistryEntry11setPropertyEPKcyj");
IOReturn ioServiceCallPlatformFn(void *service, const char *name, bool wait, void *p1, void *p2, void *p3, void *p4)
    __asm__("__ZN9IOService20callPlatformFunctionEPKcbPvS2_S2_S2_");
void *nativeGopDpuService(void *self, bool allowThrottle)
    __asm__("__ZN16NativeGopDisplay10dpuServiceEb");
}

template <typename T>
inline T &field(void *base, uintptr_t off) {
    return *reinterpret_cast<T *>(static_cast<uint8_t *>(base) + off);
}

template <typename T>
inline const T &cfield(const void *base, uintptr_t off) {
    return *reinterpret_cast<const T *>(static_cast<const uint8_t *>(base) + off);
}

bool appendTiming(void *timings, void *colors, uint32_t width, uint32_t height, const y700refresh::HardwareMode &m) {
    uint8_t data[80];
    y700refresh::fillIoavTimingData(data, width, height, m.hz);
    void *timing = ioavTimingWithData(data, 2u, 4u);
    if (!timing) return false;
    field<uint64_t>(timing, kElementId) = m.timingId;
    field<uint32_t>(timing, kElementScore) = m.score;
    ioavTimingSetColorElements(timing, colors);
    const bool ok = osArraySetObject(timings, timing);
    osObjectRelease(timing);
    return ok;
}

} // namespace

// One owner for the complete array. Keep the firmware's active mode at index 0;
// the old element was appended after 60/90/165, causing disagreement at login.
extern "C" bool y700_setup_timings(void *timings, void *colors, void *self) {
    const auto width = cfield<uint64_t>(self, kOffVideoWidth);
    const auto height = cfield<uint64_t>(self, kOffVideoHeight);
    const auto hz = cfield<uint32_t>(self, kOffRefreshHz);
    const auto *active = y700refresh::findByHz(hz);
    if (width != y700refresh::kPanelWidth || height != y700refresh::kPanelHeight ||
        !active || !appendTiming(timings, colors, width, height, *active)) return false;
    for (const auto &m : y700refresh::kModes) {
        if (m.hz != hz && !appendTiming(timings, colors, width, height, m)) return false;
    }
    return true;
}

// Hook 2: replaces NativeGopDisplay::get_timing_attributes_gated(words, fixed).
// Matches Apple's IOMobileFramebufferLegacy contract:
//   - fixed == false (display capability limits for IOMFBDisplayRefresh): [1/165 s, 1/60 s, step=0]
//   - fixed == true  (active fixed mode period): [1/fRefreshHz, 1/fRefreshHz, step=0]
extern "C" IOReturn y700_get_timing_attributes_gated(const void *self, uint64_t *words, bool fixed) {
    if (!words) return 0;
    uint32_t curHz = cfield<uint32_t>(self, kOffRefreshHz);
    if (!y700refresh::findByHz(curHz)) curHz = y700refresh::kDefaultRefreshHz;
    const uint32_t minPeriodHz = fixed ? curHz : y700refresh::kMaxRefreshHz;
    const uint32_t maxPeriodHz = fixed ? curHz : y700refresh::kMinRefreshHz;
    uint64_t minAbs = 0, maxAbs = 0;
    nanoseconds_to_absolutetime(1000000000ull / minPeriodHz, &minAbs);
    nanoseconds_to_absolutetime(1000000000ull / maxPeriodHz, &maxAbs);
    words[0] = (1ull << 32) / minPeriodHz;
    words[1] = minAbs;
    words[2] = (1ull << 32) / maxPeriodHz;
    words[3] = maxAbs;
    words[4] = 0;
    words[5] = 0;
    return 1;
}

// Hook 3: replaces NativeGopDisplay::set_digital_out_mode(colorID, timingID).
extern "C" IOReturn y700_set_digital_out_mode(void *self, uint32_t colorID, uint32_t timingID) {
    if (colorID != y700refresh::kColorID) return kIOReturnBadArgument;
    const y700refresh::HardwareMode *m = y700refresh::findByTimingId(timingID);
    if (!m) return kIOReturnBadArgument;

    const uint32_t curHz = field<uint32_t>(self, kOffRefreshHz);
    // This gated method serves one built-in panel. Retry an unconfirmed change
    // even when the next request selects the previously reported mode.
    static bool retry = false;
    if (m->hz != curHz || retry) {
        void *dpu = nativeGopDpuService(self, true);
        if (!dpu) {
            IOLog("Y700Refresh: Sm8750Dpu not ready for %u Hz (id %u)\n", m->hz, timingID);
            return kIOReturnNotReady;
        }
        const IOReturn dr = ioServiceCallPlatformFn(
            dpu, "Sm8750DpuSetRefreshHz", false,
            reinterpret_cast<void *>(static_cast<uintptr_t>(m->hz)), nullptr, nullptr, nullptr);
        if (dr != kIOReturnSuccess) {
            retry = true;
            IOLog("Y700Refresh: DPU switch %u -> %u Hz failed (%#x)\n", curHz, m->hz, dr);
            return dr;
        }
        retry = false;
        // Update NativeGopDisplay refresh state and reset VBlank period calibration so
        // vsyncAction / dispatchVsyncNotify immediately adapt to the new hardware period.
        field<uint32_t>(self, kOffRefreshHz) = m->hz;
        field<uint64_t>(self, kOffVblDue) = 0;
        field<uint64_t>(self, kOffPeriodWindowStart) = 0;
        field<uint64_t>(self, kOffPeriodLastEdge) = 0;
        field<uint32_t>(self, kOffPeriodSteps) = 0;
        field<uint64_t>(self, kOffPeriodAbs) = 0;
        __atomic_store_n(&field<uint64_t>(self, kOffCalibratedPeriodAbs), 0ull, __ATOMIC_RELEASE);
        field<uint64_t>(self, kOffLastVsyncNotifyAbs) = 0;
        IOLog("Y700Refresh: switched %u -> %u Hz (timingID %u)\n", curHz, m->hz, timingID);
    }

    const uint64_t w = field<uint64_t>(self, kOffVideoWidth);
    const uint64_t h = field<uint64_t>(self, kOffVideoHeight);
    field<uint32_t>(self, kOffDisplayWidth) = static_cast<uint32_t>(w);
    field<uint32_t>(self, kOffDisplayHeight) = static_cast<uint32_t>(h);
    ioRegSetPropNum(self, "DisplayWidth", w, 32u);
    ioRegSetPropNum(self, "DisplayHeight", h, 32u);
    if (!ioRegSetPropNum(self, "DPTimingModeId", timingID, 32u) ||
        !ioRegSetPropNum(self, "Y700ActiveRefreshHz", m->hz, 32u))
        return kIOReturnNoResources;

    if (field<uint8_t>(self, kOffDpuNightShift) == 1u) {
        void *dpu = nativeGopDpuService(self, true);
        if (dpu) {
            ioServiceCallPlatformFn(dpu, "Sm8750DpuNightShiftModeSet", false, nullptr, nullptr, nullptr, nullptr);
        }
    }
    return kIOReturnSuccess;
}
