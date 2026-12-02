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
enum { PAGE_HOME, PAGE_FLIGHT, PAGE_ROUTE, PAGE_SYSTEMS, PAGE_ALERTS, PAGE_COUNT };
enum { ARM = PAGE_COUNT, HOLD, LAND, NEXT, RESET_ROUTE, RUN_CHECK, SAMPLE,
       ACK, RESTORE };
enum { CRASH, FREEZE, DEAD_BUTTON, CUT_TEXT, OVERLAP, SLOW_RESPONSE, MEMORY_GROWTH,
       LOW_CONTRAST, BUG_COUNT };

static const char *const bug_names[BUG_COUNT] = {
    "crash", "freeze", "dead_button", "cut_text", "overlap", "slow_response",
    "memory_growth", "low_contrast"
};

typedef struct {
    const char *text;
    int action;
} Button;

typedef struct {
    const char *id, *tab, *title, *field, *guide, *note;
    Button actions[3];
} Page;

static const Page pages[PAGE_COUNT] = {
    {"home", "Home", "Cockpit overview", "DEPARTURE STATUS", "Before departure",
     "Open Flight to arm the aircraft. Check the route and review any active alerts.",
     {{"Start flight", PAGE_FLIGHT}}},
    {"flight", "Flight", "Flight controls", "AIRCRAFT STATE", "Flight sequence",
     "Arm the aircraft to start the flight. Use Hold to pause or Land to end it.",
     {{"Arm", ARM}, {"Hold", HOLD}, {"Land", LAND}}},
    {"route", "Route", "Route planner", "CURRENT WAYPOINT", "Training route",
     "The route visits Alpha, Bravo and Charlie. Reset route returns to Alpha.",
     {{"Next waypoint", NEXT}, {"Reset route", RESET_ROUTE}}},
    {"systems", "Systems", "System checks", "CHECK STATUS", "Equipment checks",
     "Run a system check or record a memory sample for this session.",
     {{"Run check", RUN_CHECK}, {"Sample memory", SAMPLE}}},
    {"alerts", "Alerts", "Alert center", "ALERT STATUS", "Training alert",
     "Review the training alert. Acknowledge it to clear the panel or restore it to repeat the drill.",
     {{"Acknowledge", ACK}, {"Restore alerts", RESTORE}}},
};

typedef struct {
    GtkWidget *widget;
    const char *role;
} Control;

typedef struct {
    GtkWidget *window, *deck, *status, *tabs[PAGE_COUNT];
    Control controls[MAX_CONTROLS];
    unsigned count, bugs, route_timer, waypoint, samples;
    gboolean truth, dirty, ready, alerts_clear;
    int page, flight, system, peer_connection;
    pid_t peer_pid;
    GPtrArray *retained;
} Cockpit;

static gboolean planted(const Cockpit *app, unsigned bug)
{
    return (app->bugs & (1u << bug)) != 0;
}

static const char *status_text(const Cockpit *app, char *text, size_t size)
{
    static const char *const flight[] = {
        "Flight ready", "Flight armed", "Flight on hold", "Flight landed"
    };
    static const char *const route[] = {"Waypoint Alpha", "Waypoint Bravo", "Waypoint Charlie"};
    switch (app->page) {
    case PAGE_FLIGHT: return flight[app->flight];
    case PAGE_ROUTE: return route[app->waypoint];
    case PAGE_SYSTEMS:
        if (app->system == RUN_CHECK) return "Checks clear";
        if (app->system != SAMPLE) return "Checks ready";
        if (app->samples == 1) return "Sample recorded";
        g_snprintf(text, size, "Samples recorded %u", app->samples);
        return text;
    case PAGE_ALERTS: return app->alerts_clear ? "Alerts cleared" : "Alert pending";
    default: return "Ready for departure";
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
    GtkWidget *deck = app->deck = place(root, gtk_fixed_new(), NULL, 0, 96, WIDTH, 560);
    record(app, label(deck, data->title, "heading", 48, 35, 704, 60), "heading");

    GtkWidget *card = place(deck, gtk_fixed_new(), "status-card", 48, 130, 704, 143);
    label(card, data->field, "field", 26, 20, 630, 30);
    gboolean cut = page == PAGE_ROUTE && planted(app, CUT_TEXT);
    app->status = label(card, "", "status", 26, 57, cut ? 155 : 630, 56);
    if (cut) gtk_label_set_ellipsize(GTK_LABEL(app->status), PANGO_ELLIPSIZE_END);
    if (page == PAGE_ALERTS && planted(app, LOW_CONTRAST))
        gtk_widget_add_css_class(app->status, "muted");
    record(app, app->status, "status");

    for (unsigned i = 0; i < G_N_ELEMENTS(data->actions) && data->actions[i].text; ++i) {
        int x = 48 + 244 * (int)i;
        if (page == PAGE_ALERTS && i == 1 && planted(app, OVERLAP)) x = 215;
        button(app, deck, data->actions[i].text, data->actions[i].action,
               i == 0 ? "primary" : NULL, x, 325, 216, 76);
    }

    GtkWidget *guide = place(deck, gtk_fixed_new(), "guide", 800, 41, 432, 360);
    label(guide, "QUICK GUIDE", "field", 29, 24, 358, 28);
    label(guide, data->guide, "guide-title", 29, 66, 358, 46);
    GtkWidget *note = label(guide, data->note, "guide-copy", 29, 132, 358, 122);
    gtk_label_set_wrap(GTK_LABEL(note), TRUE);
    gtk_label_set_yalign(GTK_LABEL(note), 0);
    refresh_status(app);
}

static gboolean next_waypoint(gpointer user)
{
    Cockpit *app = user;
    app->route_timer = 0;
    app->waypoint = (app->waypoint + 1) % 3;
    if (app->page == PAGE_ROUTE) refresh_status(app);
    return G_SOURCE_REMOVE;
}

static void retain_sample(Cockpit *app)
{
    enum { SAMPLE_BYTES = 8 * 1024 * 1024, SAMPLE_LIMIT = 8 };
    if (app->retained->len == SAMPLE_LIMIT) return;
    void *sample = g_malloc(SAMPLE_BYTES);
    memset(sample, 0xa5, SAMPLE_BYTES);
    g_ptr_array_add(app->retained, sample);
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
    case ARM:
        if (planted(app, DEAD_BUTTON)) return;
        app->flight = 1;
        break;
    case HOLD: app->flight = 2; break;
    case LAND:
        if (planted(app, CRASH)) abort();
        app->flight = 3;
        break;
    case NEXT:
        if (!planted(app, SLOW_RESPONSE)) {
            next_waypoint(app);
        } else if (!app->route_timer) {
            app->route_timer = g_timeout_add(1700, next_waypoint, app);
        }
        return;
    case RESET_ROUTE:
        g_clear_handle_id(&app->route_timer, g_source_remove);
        app->waypoint = 0;
        break;
    case RUN_CHECK:
        if (planted(app, FREEZE)) {
            const char request = 1;
            if (MsgSend(app->peer_connection, &request, sizeof request, NULL, 0) == -1)
                g_warning("System check peer was lost");
            return;
        }
        app->system = RUN_CHECK;
        break;
    case SAMPLE:
        if (planted(app, MEMORY_GROWTH)) retain_sample(app);
        if (app->samples < G_MAXUINT) ++app->samples;
        app->system = SAMPLE;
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
    gtk_window_set_title(window, "Departure cockpit");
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
    GtkWidget *rail = place(root, gtk_fixed_new(), "rail", 0, 0, WIDTH, 96);
    label(rail, "DEPARTURE DECK", "brand", 48, 24, 320, 48);
    for (int i = 0; i < PAGE_COUNT; ++i)
        app->tabs[i] = button(app, rail, pages[i].tab, i, "tab", 486 + 152 * i, 20, 138, 56);
    label(root, "TRAINING SIMULATION", "footer", 48, 688, 450, 44);
    show_page(app, PAGE_HOME);
    gtk_widget_realize(app->window);
    g_signal_connect(gtk_widget_get_frame_clock(app->window), "after-paint",
                     G_CALLBACK(after_paint), app);
    gtk_window_present(window);
}

static void freeze_peer(int pipe_write)
{
    int channel = ChannelCreate(0);
    if (write(pipe_write, &channel, sizeof channel) != sizeof channel || channel == -1) _exit(1);
    close(pipe_write);
    struct _pulse message;
    if (MsgReceive(channel, &message, sizeof message, NULL) == -1) _exit(1);
    for (;;) pause();
}

static gboolean start_peer(Cockpit *app)
{
    int ends[2], channel = -1;
    if (pipe(ends) == -1) return FALSE;
    app->peer_pid = fork();
    if (app->peer_pid == 0) {
        close(ends[0]);
        freeze_peer(ends[1]);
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
    Cockpit app = {.peer_connection = -1};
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
    if (!planted(&app, FREEZE) || start_peer(&app)) {
        app.retained = g_ptr_array_new_with_free_func(g_free);
        GtkApplication *application = gtk_application_new("org.hmi.departure", G_APPLICATION_NON_UNIQUE);
        g_signal_connect(application, "activate", G_CALLBACK(activate), &app);
        result = g_application_run(G_APPLICATION(application), 1, argv);
        g_clear_handle_id(&app.route_timer, g_source_remove);
        g_object_unref(application);
        g_ptr_array_unref(app.retained);
    } else {
        fprintf(stderr, "Could not start the cockpit check peer\n");
    }
    if (app.peer_connection != -1) ConnectDetach(app.peer_connection);
    if (app.peer_pid > 0) {
        kill(app.peer_pid, SIGKILL);
        waitpid(app.peer_pid, NULL, 0);
    }
    return result;
}
