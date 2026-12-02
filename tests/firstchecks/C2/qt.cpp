#include <QApplication>
#include <QLabel>
#include <QPainter>
#include <QPaintEngine>
#include <QPushButton>
#include <QTimer>
#include <QWindow>

#include <chrono>
#include <cstdio>

using Clock = std::chrono::steady_clock;

class Panel : public QWidget {
public:
    int engine = -1;

protected:
    void paintEvent(QPaintEvent *) override
    {
        QPainter painter(this);
        engine = painter.paintEngine() ? painter.paintEngine()->type() : -1;
        painter.fillRect(rect(), QColor("#102233"));
    }
};

static void report(const char *role, const QWidget &widget, const QString &text)
{
    QRect box = widget.geometry();
    std::printf("WIDGET %s %d %d %d %d %s\n", role, box.x(), box.y(),
                box.width(), box.height(), qPrintable(text));
}

int main(int argc, char **argv)
{
    const auto start = Clock::now();
    QCoreApplication::setAttribute(Qt::AA_UseSoftwareOpenGL);
    QApplication app(argc, argv);
    app.setStyle("Fusion");

    Panel panel;
    panel.setWindowTitle("Flight controls");
    panel.setFixedSize(640, 348);
    QLabel label("Flight controls", &panel);
    label.setGeometry(48, 48, 544, 44);
    label.setStyleSheet("color: #f3f8ff; font-size: 30px; font-weight: bold");

    const char *names[] = {"Arm", "Hold", "Reset"};
    QPushButton arm(names[0], &panel);
    QPushButton hold(names[1], &panel);
    QPushButton reset(names[2], &panel);
    QPushButton *buttons[] = {&arm, &hold, &reset};
    for (int i = 0; i < 3; ++i) {
        buttons[i]->setGeometry(48, 112 + i * 68, 544, 52);
        buttons[i]->setStyleSheet(
            "QPushButton { background: #1d4c70; color: #ffffff; border: 1px solid #4e91bf;"
            " border-radius: 7px; font-size: 20px; }"
            "QPushButton:pressed { background: #2e719a; }");
    }
    panel.show();

    QTimer firstFrame;
    QObject::connect(&firstFrame, &QTimer::timeout, &panel, [&] {
        if (panel.engine < 0 || !panel.windowHandle()->isExposed())
            return;
        firstFrame.stop();
        if (panel.engine != QPaintEngine::Raster ||
            panel.windowHandle()->surfaceType() != QSurface::RasterSurface) {
            std::fprintf(stderr, "Expected a raster window and paint engine\n");
            app.exit(1);
            return;
        }
        const double ms = std::chrono::duration<double, std::milli>(Clock::now() - start).count();
        std::printf("DRAWING platform=%s surface=raster engine=raster\n",
                    qPrintable(app.platformName()));
        report("label", label, label.text());
        for (const auto *button : buttons)
            report("button", *button, button->text());
        std::printf("STARTUP_MS %.3f\nREADY qt\n", ms);
        std::fflush(stdout);
    });
    firstFrame.start(0);
    return app.exec();
}
