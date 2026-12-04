// SPDX-License-Identifier: Apache-2.0
#define _POSIX_C_SOURCE 200809L
#include <gtk/gtk.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/neutrino.h>
#include <sys/wait.h>
#include <unistd.h>

enum { WIDTH = 1280, HEIGHT = 768, MAX_CONTROLS = 12 };
/* Menu rail on the left, screen on the right. */
enum { RAIL_WIDTH = 296, DECK_WIDTH = WIDTH - RAIL_WIDTH, MARGIN = 48, CARD_WIDTH = DECK_WIDTH - 2 * MARGIN,
       ACTION_WIDTH = 436, ACTION_GAP = 16, ACTION_HEIGHT = 124, ACTION_TOP = 444, OVERLAP_PIXELS = 62 };
enum { PAGE_HOME, PAGE_CLIMATE, PAGE_NAVIGATION, PAGE_MEDIA, PAGE_ALERTS, PAGE_COUNT };
enum { DEFROST = PAGE_COUNT, TEMP_UP, TEMP_DOWN, FAN, NEXT_TURN, CLEAR_ROUTE,
       PLAY_PAUSE, NEXT_TRACK, LOAD_COVER, ACK, RESTORE };
enum { AUTO_MODE, DEFROST_MODE, FAN_MODE };
enum { TEMP_MIN = 16, TEMP_MAX = 30, TEMP_DEFAULT = 22 };
enum { CRASH, FREEZE, DEAD_BUTTON, CUT_TEXT, OVERLAP, SLOW_RESPONSE, MEMORY_GROWTH,
       LOW_CONTRAST, DEEP_FREEZE, BUG_COUNT };

static const char *const bug_names[BUG_COUNT] = {
    "crash", "freeze", "dead_button", "cut_text", "overlap", "slow_response",
    "memory_growth", "low_contrast", "deep_freeze"
};

typedef struct {
    const char *text;
    int action;
} Button;

typedef struct {
    const char *id, *tab, *title, *field;
    Button actions[4];
} Page;

static const Page pages[PAGE_COUNT] = {
    {"home", "Home", "Drive", "Vehicle status", {{"Climate", PAGE_CLIMATE}}},
    {"climate", "Climate", "Climate", "Cabin temperature",
     {{"Defrost", DEFROST}, {"Temp +", TEMP_UP}, {"Temp -", TEMP_DOWN}, {"Fan", FAN}}},
    {"navigation", "Navigation", "Navigation", "Next street",
     {{"Next turn", NEXT_TURN}, {"Clear route", CLEAR_ROUTE}}},
    {"media", "Media", "Media", "Current track",
     {{"Play or pause", PLAY_PAUSE}, {"Next track", NEXT_TRACK}, {"Load cover art", LOAD_COVER}}},
    {"alerts", "Alerts", "Alerts", "Vehicle alerts",
     {{"Acknowledge", ACK}, {"Restore alerts", RESTORE}}},
};

static const char *const streets[] = {"Greenwood Boulevard", "Cedar Avenue", "Harbor Street"};
static const char *const tracks[] = {"Daybreak", "City Lights", "Night Drive"};

typedef struct {
    GtkWidget *widget;
    const char *role;
} Control;

typedef struct {
    GtkWidget *window, *deck, *status, *tabs[PAGE_COUNT];
    Control controls[MAX_CONTROLS];
    unsigned count, bugs, track_timer, street, track, covers;
    gboolean truth, dirty, ready, alerts_clear, route_cleared, playing;
    int page, temperature, climate_mode, peer_connection;
    pid_t peer_pid;
    GPtrArray *retained;
} Cockpit;

static gboolean planted(const Cockpit *app, unsigned bug)
{
    return (app->bugs & (1u << bug)) != 0;
}

static const char *status_text(const Cockpit *app, char *text, size_t size)
{
    static const char *const modes[] = {"Auto", "Defrost", "Fan"};
    switch (app->page) {
    case PAGE_CLIMATE:
        g_snprintf(text, size, "%d C | %s", app->temperature, modes[app->climate_mode]);
        return text;
    case PAGE_NAVIGATION: return app->route_cleared ? "Route cleared" : streets[app->street];
    case PAGE_MEDIA: {
        const char *playback = app->playing ? "Playing" : "Paused";
        if (app->covers)
            g_snprintf(text, size, "%s | %s | Cover loaded %u", tracks[app->track], playback, app->covers);
        else
            g_snprintf(text, size, "%s | %s", tracks[app->track], playback);
        return text;
    }
    case PAGE_ALERTS: return app->alerts_clear ? "Alerts cleared" : "Low tyre pressure";
    default: return "Ready to drive";
    }
}

static GtkWidget *place(GtkWidget *deck, GtkWidget *child, const char *style,
                        int x, int y, int width, int height)
{
    if (style) gtk_widget_add_css_class(child, style);
    gtk_widget_set_size_request(child, width, height);
    gtk_fixed_put(GTK_FIXED(deck), child, x, y);
    return child;
}

static GtkWidget *label(GtkWidget *deck, const char *text, const char *style,
                        int x, int y, int width, int height)
{
    GtkWidget *widget = gtk_label_new(text);
    gtk_label_set_xalign(GTK_LABEL(widget), 0);
    return place(deck, widget, style, x, y, width, height);
}

static void record(Cockpit *app, GtkWidget *widget, const char *role)
{
    g_assert(app->count < G_N_ELEMENTS(app->controls));
    app->controls[app->count++] = (Control){widget, role};
}

static void button_clicked(GtkButton *button, gpointer user);

static GtkWidget *button(Cockpit *app, GtkWidget *deck, const char *text, int action,
                         const char *style, int x, int y, int width, int height)
{
    GtkWidget *widget = gtk_button_new_with_label(text);
    gtk_widget_set_focus_on_click(widget, FALSE);
    place(deck, widget, style, x, y, width, height);
    g_object_set_data(G_OBJECT(widget), "cockpit-action", GINT_TO_POINTER(action));
    g_signal_connect(widget, "clicked", G_CALLBACK(button_clicked), app);
    record(app, widget, "button");
    return widget;
}

static void refresh_status(Cockpit *app)
{
    char text[64];
    gtk_label_set_text(GTK_LABEL(app->status), status_text(app, text, sizeof text));
    app->dirty = TRUE;
    gtk_widget_queue_draw(app->status);
}

static void show_page(Cockpit *app, int page)
{
    if (app->deck) {
        gtk_widget_remove_css_class(app->tabs[app->page], "selected");
        gtk_fixed_remove(GTK_FIXED(gtk_window_get_child(GTK_WINDOW(app->window))), app->deck);
    }
    app->count = PAGE_COUNT;
    app->page = page;
    gtk_widget_add_css_class(app->tabs[page], "selected");

    const Page *data = &pages[page];
    GtkWidget *root = gtk_window_get_child(GTK_WINDOW(app->window));
    GtkWidget *deck = app->deck = place(root, gtk_fixed_new(), NULL, RAIL_WIDTH, 0, DECK_WIDTH, HEIGHT);
    record(app, label(deck, data->title, "heading", MARGIN, 36, CARD_WIDTH, 82), "heading");

    GtkWidget *card = place(deck, gtk_fixed_new(), "status-card", MARGIN, 138, CARD_WIDTH, 274);
    label(card, data->field, "field", 36, 52, CARD_WIDTH - 72, 36);
    gboolean cut = page == PAGE_NAVIGATION && planted(app, CUT_TEXT);
    app->status = label(card, "", "status", 36, 112, cut ? 214 : CARD_WIDTH - 72, 88);
    if (cut) gtk_label_set_ellipsize(GTK_LABEL(app->status), PANGO_ELLIPSIZE_END);
    if (page == PAGE_ALERTS && planted(app, LOW_CONTRAST))
        gtk_widget_add_css_class(app->status, "muted");
    record(app, app->status, "status");

    unsigned total = 0;
    while (total < G_N_ELEMENTS(data->actions) && data->actions[total].text) ++total;
    for (unsigned i = 0; i < total; ++i) {
        /* Two columns of equal buttons. Each is under half the screen width. */
        int column = (int)(i % 2), row = (int)(i / 2);
        int x = MARGIN + (ACTION_WIDTH + ACTION_GAP) * column;
        int width = ACTION_WIDTH;
        if (page == PAGE_ALERTS && i == 1 && planted(app, OVERLAP)) x = MARGIN + ACTION_WIDTH - OVERLAP_PIXELS;
        button(app, deck, data->actions[i].text, data->actions[i].action,
               i == 0 ? "primary" : NULL, x, ACTION_TOP + (ACTION_HEIGHT + ACTION_GAP) * row,
               width, ACTION_HEIGHT);
    }
    refresh_status(app);
}

static gboolean next_track(gpointer user)
{
    Cockpit *app = user;
    app->track_timer = 0;
    app->track = (app->track + 1) % G_N_ELEMENTS(tracks);
    app->covers = 0;
    if (app->page == PAGE_MEDIA) refresh_status(app);
    return G_SOURCE_REMOVE;
}

static void retain_cover(Cockpit *app)
{
    enum { COVER_BYTES = 8 * 1024 * 1024, COVER_LIMIT = 8 };
    if (app->retained->len == COVER_LIMIT) return;
    void *cover = g_malloc(COVER_BYTES);
    memset(cover, 0xa5, COVER_BYTES);
    g_ptr_array_add(app->retained, cover);
}

static void wait_for_media(Cockpit *app)
{
    const char request = 1;
    if (MsgSend(app->peer_connection, &request, sizeof request, NULL, 0) == -1)
        g_warning("Media service disconnected");
}

static void button_clicked(GtkButton *button, gpointer user)
{
    Cockpit *app = user;
    int action = GPOINTER_TO_INT(g_object_get_data(G_OBJECT(button), "cockpit-action"));
    if (action < PAGE_COUNT) {
        if (app->page != action) show_page(app, action);
        return;
    }

    switch (action) {
    case DEFROST:
        if (planted(app, FREEZE)) {
            wait_for_media(app);
            return;
        }
        app->climate_mode = app->climate_mode == DEFROST_MODE ? AUTO_MODE : DEFROST_MODE;
        break;
    case TEMP_UP:
        if (planted(app, DEAD_BUTTON)) return;
        app->temperature = MIN(app->temperature + 1, TEMP_MAX);
        break;
    case TEMP_DOWN: app->temperature = MAX(app->temperature - 1, TEMP_MIN); break;
    case FAN:
        if (planted(app, CRASH)) abort();
        app->climate_mode = app->climate_mode == FAN_MODE ? AUTO_MODE : FAN_MODE;
        break;
    case NEXT_TURN:
        app->street = app->route_cleared ? 0 : (app->street + 1) % G_N_ELEMENTS(streets);
        app->route_cleared = FALSE;
        break;
    case CLEAR_ROUTE:
        if (planted(app, DEEP_FREEZE) && !app->route_cleared
            && app->street == G_N_ELEMENTS(streets) - 1) {
            wait_for_media(app);
            return;
        }
        app->route_cleared = TRUE;
        break;
    case PLAY_PAUSE: app->playing = !app->playing; break;
    case NEXT_TRACK:
        if (!planted(app, SLOW_RESPONSE)) {
            next_track(app);
        } else if (!app->track_timer) {
            app->track_timer = g_timeout_add(1700, next_track, app);
        }
        return;
    case LOAD_COVER:
        if (planted(app, MEMORY_GROWTH)) retain_cover(app);
        if (app->covers < G_MAXUINT) ++app->covers;
        break;
    case ACK: app->alerts_clear = TRUE; break;
    case RESTORE: app->alerts_clear = FALSE; break;
    }
    refresh_status(app);
}

static gboolean publish_truth(Cockpit *app)
{
    char status[64];
    GString *json = g_string_new(NULL);
    /* Panel strings contain plain ASCII with no JSON escape characters. */
    g_string_append_printf(json, "{\"screen\":\"%s\",\"status\":\"%s\",\"bugs\":[",
                           pages[app->page].id, status_text(app, status, sizeof status));
    const char *comma = "";
    for (unsigned i = 0; i < BUG_COUNT; ++i) {
        if (!planted(app, i)) continue;
        g_string_append_printf(json, "%s\"%s\"", comma, bug_names[i]);
        comma = ",";
    }
    g_string_append(json, "],\"controls\":[");
    comma = "";
    for (unsigned i = 0; i < app->count; ++i) {
        const Control *control = &app->controls[i];
        GtkWidget *widget = control->widget;
        graphene_rect_t box;
        if (!gtk_widget_compute_bounds(widget, app->window, &box)) continue;
        const char *text = GTK_IS_BUTTON(widget) ? gtk_button_get_label(GTK_BUTTON(widget))
                                                 : gtk_label_get_text(GTK_LABEL(widget));
        g_string_append_printf(json, "%s{\"role\":\"%s\",\"text\":\"%s\","
                               "\"box\":[%.0f,%.0f,%.0f,%.0f]}", comma, control->role, text,
                               box.origin.x, box.origin.y, box.size.width, box.size.height);
        comma = ",";
    }
    g_string_append(json, "]}\n");
    gboolean written = g_file_set_contents("truth.json", json->str, (gssize)json->len, NULL);
    g_string_free(json, TRUE);
    return written;
}

static void after_paint(GdkFrameClock *clock, gpointer user)
{
    (void)clock;
    Cockpit *app = user;
    if (app->dirty) {
        if (app->truth && !publish_truth(app)) {
            g_warning("Could not write scoring state");
            return;
        }
        app->dirty = FALSE;
    }
    if (app->ready) return;
    GskRenderer *renderer = gtk_native_get_renderer(GTK_NATIVE(app->window));
    if (!GSK_IS_CAIRO_RENDERER(renderer)) {
        g_warning("Cockpit requires the Cairo renderer");
        g_application_quit(G_APPLICATION(gtk_window_get_application(GTK_WINDOW(app->window))));
        return;
    }
    app->ready = g_file_set_contents("ready", "READY cockpit\n", -1, NULL);
}

static void activate(GtkApplication *application, gpointer user)
{
    Cockpit *app = user;
    app->window = gtk_application_window_new(application);
    GtkWindow *window = GTK_WINDOW(app->window);
    gtk_window_set_title(window, "Drive cockpit");
    gtk_window_set_default_size(window, WIDTH, HEIGHT);
    gtk_window_set_resizable(window, FALSE);
    gtk_window_set_decorated(window, FALSE);

    GtkCssProvider *style = gtk_css_provider_new();
    gtk_css_provider_load_from_path(style, "panel.css");
    gtk_style_context_add_provider_for_display(gtk_widget_get_display(app->window),
        GTK_STYLE_PROVIDER(style), GTK_STYLE_PROVIDER_PRIORITY_APPLICATION);
    g_object_unref(style);

    GtkWidget *root = gtk_fixed_new();
    gtk_window_set_child(window, root);
    GtkWidget *rail = place(root, gtk_fixed_new(), "rail", 0, 0, RAIL_WIDTH, HEIGHT);
    for (int i = 0; i < PAGE_COUNT; ++i)
        app->tabs[i] = button(app, rail, pages[i].tab, i, "tab", 24, 40 + 128 * i, RAIL_WIDTH - 24, 104);
    show_page(app, PAGE_HOME);
    gtk_widget_realize(app->window);
    g_signal_connect(gtk_widget_get_frame_clock(app->window), "after-paint",
                     G_CALLBACK(after_paint), app);
    gtk_window_present(window);
}

static gboolean start_peer(Cockpit *app)
{
    int ends[2], channel = -1;
    if (pipe(ends) == -1) return FALSE;
    app->peer_pid = fork();
    if (app->peer_pid == 0) {
        close(ends[0]);
        char fd[32];
        g_snprintf(fd, sizeof fd, "%d", ends[1]);
        execl("./mediasvc", "./mediasvc", fd, (char *)NULL);
        _exit(1);
    }
    close(ends[1]);
    ssize_t received = read(ends[0], &channel, sizeof channel);
    close(ends[0]);
    if (app->peer_pid == -1 || received != sizeof channel || channel == -1) return FALSE;
    char pid[32];
    g_snprintf(pid, sizeof pid, "%ld\n", (long)app->peer_pid);
    app->peer_connection = ConnectAttach(0, app->peer_pid, channel, _NTO_SIDE_CHANNEL, 0);
    return app->peer_connection != -1 && g_file_set_contents("peer.pid", pid, -1, NULL);
}

static gboolean read_switches(Cockpit *app, const char *list)
{
    g_auto(GStrv) names = g_strsplit(list, ",", -1);
    if (!names[0]) return FALSE;
    for (unsigned i = 0; names[i]; ++i) {
        unsigned bug = 0;
        while (bug < BUG_COUNT && strcmp(names[i], bug_names[bug])) ++bug;
        if (bug == BUG_COUNT) return FALSE;
        app->bugs |= 1u << bug;
    }
    return TRUE;
}

int main(int argc, char **argv)
{
    Cockpit app = {.temperature = TEMP_DEFAULT, .peer_connection = -1};
    for (int i = 1; i < argc; ++i) {
        if (!strcmp(argv[i], "--truth")) {
            app.truth = TRUE;
        } else if (!strcmp(argv[i], "--bugs") && i + 1 < argc && read_switches(&app, argv[++i])) {
            continue;
        } else {
            fprintf(stderr, "Usage: cockpit [--truth] [--bugs switch,switch]\n");
            return 2;
        }
    }

    int result = 1;
    gboolean needs_peer = planted(&app, FREEZE) || planted(&app, DEEP_FREEZE);
    if (!needs_peer || start_peer(&app)) {
        app.retained = g_ptr_array_new_with_free_func(g_free);
        GtkApplication *application = gtk_application_new("org.hmi.drive", G_APPLICATION_NON_UNIQUE);
        g_signal_connect(application, "activate", G_CALLBACK(activate), &app);
        result = g_application_run(G_APPLICATION(application), 1, argv);
        g_clear_handle_id(&app.track_timer, g_source_remove);
        g_object_unref(application);
        g_ptr_array_unref(app.retained);
    } else {
        fprintf(stderr, "Could not start the cockpit media service\n");
    }
    if (app.peer_connection != -1) ConnectDetach(app.peer_connection);
    if (app.peer_pid > 0) {
        kill(app.peer_pid, SIGKILL);
        waitpid(app.peer_pid, NULL, 0);
    }
    return result;
}
