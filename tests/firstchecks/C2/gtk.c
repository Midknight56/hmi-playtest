#include <gtk/gtk.h>
#include <stdio.h>

struct panel {
    GtkWidget *window;
    GtkWidget *label;
    GtkWidget *buttons[3];
    gint64 start;
    gboolean reported;
};

static void report(GtkWidget *window, GtkWidget *widget, const char *role,
                   const char *text)
{
    graphene_rect_t box;
    if (gtk_widget_compute_bounds(widget, window, &box))
        printf("WIDGET %s %.0f %.0f %.0f %.0f %s\n", role,
               box.origin.x, box.origin.y, box.size.width, box.size.height, text);
}

static void first_frame(GdkFrameClock *clock, gpointer data)
{
    (void)clock;
    struct panel *panel = data;
    if (panel->reported)
        return;
    panel->reported = TRUE;

    double ms = (g_get_monotonic_time() - panel->start) / 1000.0;
    GtkNative *native = GTK_NATIVE(panel->window);
    GskRenderer *renderer = gtk_native_get_renderer(native);
    if (!GSK_IS_CAIRO_RENDERER(renderer)) {
        fprintf(stderr, "Expected GskCairoRenderer\n");
        g_application_quit(G_APPLICATION(gtk_window_get_application(GTK_WINDOW(panel->window))));
        return;
    }
    printf("DRAWING display=%s renderer=%s\n",
           G_OBJECT_TYPE_NAME(gtk_widget_get_display(panel->window)),
           G_OBJECT_TYPE_NAME(renderer));
    report(panel->window, panel->label, "label", gtk_label_get_text(GTK_LABEL(panel->label)));
    for (int i = 0; i < 3; ++i) {
        GtkWidget *button = panel->buttons[i];
        report(panel->window, button, "button", gtk_button_get_label(GTK_BUTTON(button)));
    }
    printf("STARTUP_MS %.3f\nREADY gtk\n", ms);
    fflush(stdout);
}

static void activate(GtkApplication *app, gpointer data)
{
    struct panel *panel = data;
    panel->window = gtk_application_window_new(app);
    gtk_window_set_title(GTK_WINDOW(panel->window), "Flight controls");
    gtk_window_set_default_size(GTK_WINDOW(panel->window), 640, 348);
    gtk_window_set_resizable(GTK_WINDOW(panel->window), FALSE);
    gtk_window_set_decorated(GTK_WINDOW(panel->window), FALSE);

    GtkCssProvider *style = gtk_css_provider_new();
    gtk_css_provider_load_from_string(style,
        "window { background: #102233; }"
        "label.heading { color: #f3f8ff; font-size: 30px; font-weight: bold; }"
        "button { color: white; background: #1d4c70; border: 1px solid #4e91bf;"
        " border-radius: 7px; font-size: 20px; box-shadow: none; }"
        "button:active { background: #2e719a; }");
    gtk_style_context_add_provider_for_display(gtk_widget_get_display(panel->window),
        GTK_STYLE_PROVIDER(style), GTK_STYLE_PROVIDER_PRIORITY_APPLICATION);
    g_object_unref(style);

    GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 16);
    gtk_widget_set_margin_start(box, 48);
    gtk_widget_set_margin_end(box, 48);
    gtk_widget_set_margin_top(box, 48);
    gtk_window_set_child(GTK_WINDOW(panel->window), box);

    panel->label = gtk_label_new("Flight controls");
    gtk_label_set_xalign(GTK_LABEL(panel->label), 0);
    gtk_widget_add_css_class(panel->label, "heading");
    gtk_widget_set_size_request(panel->label, -1, 48);
    gtk_box_append(GTK_BOX(box), panel->label);

    const char *names[] = {"Arm", "Hold", "Reset"};
    for (int i = 0; i < 3; ++i) {
        panel->buttons[i] = gtk_button_new_with_label(names[i]);
        gtk_widget_set_size_request(panel->buttons[i], -1, 52);
        gtk_box_append(GTK_BOX(box), panel->buttons[i]);
    }

    gtk_widget_realize(panel->window);
    GdkFrameClock *clock = gtk_widget_get_frame_clock(panel->window);
    g_signal_connect(clock, "after-paint", G_CALLBACK(first_frame), panel);
    gtk_window_present(GTK_WINDOW(panel->window));
}

int main(int argc, char **argv)
{
    struct panel panel = {.start = g_get_monotonic_time()};
    GtkApplication *app = gtk_application_new("org.hmi.flightcontrols", G_APPLICATION_NON_UNIQUE);
    g_signal_connect(app, "activate", G_CALLBACK(activate), &panel);
    int result = g_application_run(G_APPLICATION(app), argc, argv);
    g_object_unref(app);
    return result;
}
