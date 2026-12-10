/*
 * patient-desktop.c - make the desktop patient with programs that are slow to answer.
 *
 * Built into /usr/lib/personal-os/patient-desktop.so when the image is made,
 * and loaded into the desktop program (labwc) only, by personal-os-desktop.
 *
 * The desktop passes on to a program what the pointer and the keyboard do
 * over its windows. For a program that does not read for a while - it is
 * busy, the computer is short of memory, its compartment holds it back - the
 * desktop keeps what it could not pass on in a store of 4096 bytes. When
 * that is full, the desktop ends the program's connection: its windows are
 * gone at once, and most programs then end, with whatever was not saved.
 * With the version of the desktop program that this system comes with that takes about a
 * second and a half of pointer movement over the window of a program that
 * does not answer.
 *
 * Newer versions of the desktop program let that store grow to one megabyte
 * ("Increase max client buffer size to make slow clients less likely to
 * terminate"). This does the same for the version here: one call, right
 * after the desktop has made its display. Nothing else is changed.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stddef.h>
#include <stdlib.h>

struct wl_display;

#define ROOM (1024 * 1024)

struct wl_display *wl_display_create(void);

struct wl_display *wl_display_create(void)
{
	struct wl_display *(*create)(void);
	void (*set_room)(struct wl_display *, size_t);
	struct wl_display *display;

	*(void **)(&create) = dlsym(RTLD_NEXT, "wl_display_create");
	*(void **)(&set_room) = dlsym(RTLD_NEXT, "wl_display_set_default_max_buffer_size");
	if (!create)
		return NULL;
	display = create();
	if (display && set_room)
		set_room(display, ROOM);
	return display;
}

/* For the desktop program alone: what it starts must not inherit this. */
__attribute__((constructor)) static void only_here(void)
{
	unsetenv("LD_PRELOAD");
}
