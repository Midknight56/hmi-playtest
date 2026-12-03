Agent run on gtk4-demo, an app that ships in the QNX quick start image (not our code), after the contrast rule fix (commit e8eb530).
Command: bash tests/target/stock_app.sh <machine> gtk4-demo 80
Result: 80 inputs, 2 screens mapped (the report counts 80 observations), 0 confirmed findings. The report's transitions show Tap Run twice with no change, so the greyed out Run button was found disabled and its faint label was not counted.
The earlier run, before the fix, flagged that label: ../../history/gtk4-demo-before-contrast-fix/README.txt
Active QEMU guests on the PC: 12 at start, 9 at end. 3 Dec 2026.
Report page: index.html
