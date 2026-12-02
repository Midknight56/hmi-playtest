#define _POSIX_C_SOURCE 200809L

#include <screen/screen.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

enum { width = 640, height = 348 };

struct widget {
    const char *role;
    int x, y, w, h;
    const char *text;
};

static const struct widget widgets[] = {
    {"label", 48, 48, 544, 44, "Flight controls"},
    {"button", 48, 112, 544, 52, "Arm"},
    {"button", 48, 180, 544, 52, "Hold"},
    {"button", 48, 248, 544, 52, "Reset"},
};

/* Five columns by seven rows for each letter used on the panel. */
static const uint8_t glyphs[26][7] = {
    ['A'-'A'] = {14, 17, 17, 31, 17, 17, 17},
    ['C'-'A'] = {14, 17, 16, 16, 16, 17, 14},
    ['D'-'A'] = {30, 17, 17, 17, 17, 17, 30},
    ['E'-'A'] = {31, 16, 16, 30, 16, 16, 31},
    ['F'-'A'] = {31, 16, 16, 30, 16, 16, 16},
    ['G'-'A'] = {14, 17, 16, 23, 17, 17, 14},
    ['H'-'A'] = {17, 17, 17, 31, 17, 17, 17},
    ['I'-'A'] = {31, 4, 4, 4, 4, 4, 31},
    ['L'-'A'] = {16, 16, 16, 16, 16, 16, 31},
    ['M'-'A'] = {17, 27, 21, 21, 17, 17, 17},
    ['N'-'A'] = {17, 25, 21, 19, 17, 17, 17},
    ['O'-'A'] = {14, 17, 17, 17, 17, 17, 14},
    ['R'-'A'] = {30, 17, 17, 30, 20, 18, 17},
    ['S'-'A'] = {15, 16, 16, 14, 1, 1, 30},
    ['T'-'A'] = {31, 4, 4, 4, 4, 4, 4},
};

struct canvas {
    uint8_t *pixels;
    int stride;
};

static void fill(struct canvas c, int x, int y, int w, int h, uint32_t rgba)
{
    for (int row = y; row < y + h; ++row) {
        uint8_t *p = c.pixels + row * c.stride + x * 4;
        for (int col = 0; col < w; ++col, p += 4) {
            /* The virtual display reads blue first from this buffer. */
            p[0] = rgba >> 8;
            p[1] = rgba >> 16;
            p[2] = rgba >> 24;
            p[3] = rgba;
        }
    }
}

static void draw_text(struct canvas c, int x, int y, int scale, const char *text)
{
    for (; *text; ++text, x += 6 * scale) {
        int letter = *text;
        if (letter >= 'a' && letter <= 'z')
            letter -= 'a' - 'A';
        if (letter < 'A' || letter > 'Z')
            continue;
        for (int row = 0; row < 7; ++row)
            for (int col = 0; col < 5; ++col)
                if (glyphs[letter - 'A'][row] & (16 >> col))
                    fill(c, x + col * scale, y + row * scale, scale, scale, 0xf3f8ffff);
    }
}

static void draw(struct canvas canvas)
{
    fill(canvas, 0, 0, width, height, 0x102233ff);
    for (size_t i = 0; i < sizeof(widgets) / sizeof(widgets[0]); ++i) {
        const struct widget *w = &widgets[i];
        int x = w->x;
        int scale = 4;
        if (i != 0) {
            scale = 3;
            fill(canvas, w->x, w->y, w->w, w->h, 0x4e91bfff);
            fill(canvas, w->x + 1, w->y + 1, w->w - 2, w->h - 2, 0x1d4c70ff);
            const int text_width = (6 * (int)strlen(w->text) - 1) * scale;
            x += (w->w - text_width) / 2;
        }
        draw_text(canvas, x, w->y + (w->h - 7 * scale) / 2, scale, w->text);
    }
}

#define CHECK(call) do { if ((call) == -1) { perror(#call); goto cleanup; } } while (0)

int main(int argc, char **argv)
{
    struct timespec start, end;
    clock_gettime(CLOCK_MONOTONIC, &start);
    const int check = argc == 2 && strcmp(argv[1], "--check") == 0;
    int status = 1;
    screen_context_t context = NULL;
    screen_window_t window = NULL;
    screen_buffer_t buffer;
    void *pixels;
    int stride;
    int size[] = {width, height};
    int position[] = {32, 32};
    int dirty[] = {0, 0, width, height};
    int format = SCREEN_FORMAT_RGBA8888;
    int usage = SCREEN_USAGE_WRITE;
    int visible = 1;

    CHECK(screen_create_context(&context, SCREEN_APPLICATION_CONTEXT));
    CHECK(screen_create_window(&window, context));
    CHECK(screen_set_window_property_iv(window, SCREEN_PROPERTY_USAGE, &usage));
    CHECK(screen_set_window_property_iv(window, SCREEN_PROPERTY_FORMAT, &format));
    CHECK(screen_set_window_property_iv(window, SCREEN_PROPERTY_BUFFER_SIZE, size));
    CHECK(screen_set_window_property_iv(window, SCREEN_PROPERTY_SIZE, size));
    CHECK(screen_set_window_property_iv(window, SCREEN_PROPERTY_POSITION, position));
    CHECK(screen_create_window_buffers(window, 1));
    CHECK(screen_get_window_property_pv(window, SCREEN_PROPERTY_RENDER_BUFFERS, (void **)&buffer));
    CHECK(screen_get_buffer_property_pv(buffer, SCREEN_PROPERTY_POINTER, &pixels));
    CHECK(screen_get_buffer_property_iv(buffer, SCREEN_PROPERTY_STRIDE, &stride));

    draw((struct canvas){pixels, stride});
    CHECK(screen_set_window_property_iv(window, SCREEN_PROPERTY_VISIBLE, &visible));
    CHECK(screen_post_window(window, buffer, 1, dirty, 0));
    clock_gettime(CLOCK_MONOTONIC, &end);

    double ms = (end.tv_sec - start.tv_sec) * 1000.0 + (end.tv_nsec - start.tv_nsec) / 1e6;
    puts("DRAWING buffer=RGBA8888 writer=cpu");
    for (size_t i = 0; i < sizeof(widgets) / sizeof(widgets[0]); ++i) {
        const struct widget *w = &widgets[i];
        printf("WIDGET %s %d %d %d %d %s\n", w->role, w->x, w->y, w->w, w->h, w->text);
    }
    printf("STARTUP_MS %.3f\nREADY plain\n", ms);
    fflush(stdout);
    status = 0;

    if (!check)
        for (;;)
            nanosleep(&(struct timespec){.tv_sec = 1}, NULL);

cleanup:
    if (window)
        screen_destroy_window(window);
    if (context)
        screen_destroy_context(context);
    return status;
}
