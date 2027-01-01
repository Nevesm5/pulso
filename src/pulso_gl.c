// FPS em jogos OpenGL (carregado com LD_PRELOAD)
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static void count_frame(void) {
    static struct timespec start;
    static int frames;
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    if (!start.tv_sec) start = now;
    static struct timespec last;
    static double worst;
    if (last.tv_sec) {
        double ms = (now.tv_sec - last.tv_sec) * 1e3 + (now.tv_nsec - last.tv_nsec) / 1e6;
        if (ms > worst && ms < 1000) worst = ms;
    }
    last = now;
    frames++;
    double s = now.tv_sec - start.tv_sec + (now.tv_nsec - start.tv_nsec) / 1e9;
    if (s < 0.5) return;
    char path[4096];
    const char *home = getenv("HOME");
    if (home) {
        snprintf(path, sizeof path, "%s/.cache/pulso/fps", home);
        FILE *f = fopen(path, "w");
        if (f) { fprintf(f, "%.0f %.1f %.1f\n", frames / s, 1000 * s / frames, worst); fclose(f); }
    }
    frames = 0;
    worst = 0;
    start = now;
}

static void *find(const char *name, const char *lib) {
    void *fn = dlsym(RTLD_NEXT, name);
    if (!fn) {
        void *h = dlopen(lib, RTLD_LAZY);
        if (h) fn = dlsym(h, name);
    }
    return fn;
}

void glXSwapBuffers(void *display, unsigned long drawable) {
    static void (*next)(void *, unsigned long);
    if (!next) next = find("glXSwapBuffers", "libGL.so.1");
    count_frame();
    if (next) next(display, drawable);
}

unsigned int eglSwapBuffers(void *display, void *surface) {
    static unsigned int (*next)(void *, void *);
    if (!next) next = find("eglSwapBuffers", "libEGL.so.1");
    count_frame();
    return next ? next(display, surface) : 0;
}

void *glXGetProcAddressARB(const unsigned char *name) {
    static void *(*next)(const unsigned char *);
    if (!strcmp((const char *)name, "glXSwapBuffers")) return (void *)glXSwapBuffers;
    if (!next) next = find("glXGetProcAddressARB", "libGL.so.1");
    return next ? next(name) : NULL;
}

void *glXGetProcAddress(const unsigned char *name) {
    return glXGetProcAddressARB(name);
}
