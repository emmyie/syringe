// Sends pointer input to a throwaway KWin through KDE's fake-input protocol.
// It refuses any compositor except the private one that check.sh starts.
//
//   inject STEP...   move:X:Y  click:CODE  axis:AXIS:VALUE  sleep:MS
#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <wayland-client.h>
#include "fake-input.h"

static struct org_kde_kwin_fake_input *fake;

static void global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t ver) {
    (void)d;
    if (strcmp(iface, org_kde_kwin_fake_input_interface.name) == 0 && ver >= 3)
        fake = wl_registry_bind(r, name, &org_kde_kwin_fake_input_interface, 3);
}
static void global_remove(void *d, struct wl_registry *r, uint32_t name) { (void)d; (void)r; (void)name; }
static const struct wl_registry_listener listener = { global, global_remove };

static void nap(long ms) {
    struct timespec t = { ms / 1000, (ms % 1000) * 1000000L };
    nanosleep(&t, NULL);
}

int main(int argc, char **argv) {
    const char *socket = getenv("WAYLAND_DISPLAY");
    if (!socket || strcmp(socket, "s2b-virtual") != 0) {
        fputs("inject: refusing to send input outside the private compositor\n", stderr);
        return 2;
    }
    struct wl_display *dpy = wl_display_connect(socket);
    if (!dpy) { perror("inject: connect"); return 1; }
    wl_registry_add_listener(wl_display_get_registry(dpy), &listener, NULL);
    wl_display_roundtrip(dpy);
    if (!fake) { fputs("inject: the compositor offers no fake input\n", stderr); return 1; }
    org_kde_kwin_fake_input_authenticate(fake, "s2b-probe", "input test");
    for (int i = 1; i < argc; i++) {
        unsigned code;
        double a, b;
        if (sscanf(argv[i], "move:%lf:%lf", &a, &b) == 2) {
            org_kde_kwin_fake_input_pointer_motion_absolute(fake, wl_fixed_from_double(a), wl_fixed_from_double(b));
        } else if (sscanf(argv[i], "click:%u", &code) == 1) {
            org_kde_kwin_fake_input_button(fake, code, WL_POINTER_BUTTON_STATE_PRESSED);
            wl_display_roundtrip(dpy);
            nap(60);
            org_kde_kwin_fake_input_button(fake, code, WL_POINTER_BUTTON_STATE_RELEASED);
        } else if (sscanf(argv[i], "axis:%u:%lf", &code, &a) == 2) {
            org_kde_kwin_fake_input_axis(fake, code, wl_fixed_from_double(a));
        } else if (sscanf(argv[i], "sleep:%lf", &a) == 1) {
            nap((long)a);
        } else {
            fprintf(stderr, "inject: unknown step %s\n", argv[i]);
            return 1;
        }
        if (wl_display_roundtrip(dpy) < 0) { fputs("inject: lost the compositor\n", stderr); return 1; }
        nap(150);
    }
    wl_display_disconnect(dpy);
    return 0;
}
