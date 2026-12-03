Agent run on gtk4-demo, an app that ships in the QNX quick start image (not our code).
Command: bash tests/target/stock_app.sh <machine> gtk4-demo 80
Result: 80 inputs, 2 screens mapped (the report counts 80 observations), 1 confirmed finding: "Run has a contrast ratio of 2.20 to 1".
The Run button is greyed out (disabled) on that page: assets/1/screens/before.png. The contrast rule should skip disabled controls, so this is a false alarm of our own rule, not a bug in the app.
Active QEMU guests on the PC: 9 at start, 8 at end. 3 Dec 2026.
Report page: index.html
