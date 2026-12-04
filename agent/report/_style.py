# SPDX-License-Identifier: Apache-2.0
"""The report stylesheet travels inside the generated page."""

STYLE = """
:root {
  --page: #ffffff; --panel: #f6f3ee; --ink: #1f1b16; --muted: #5b5248;
  --orange: #ff7a1a; --orange-ink: #a63f00; --orange-tint: #fff0e2;
  --blue: #3a86ff; --link: #1d5bc4; --line: #e3dccf; --cockpit: #232019;
  color-scheme: light;
  background: var(--page);
  color: var(--ink);
  font: 17px/1.55 system-ui, sans-serif;
}
* { box-sizing: border-box; }
body { margin: 0; overflow-wrap: anywhere; }
.masthead { background: var(--page); border-bottom: 1px solid var(--line); border-top: 6px solid var(--orange); }
.header-row {
  width: min(1840px, calc(100% - 64px));
  margin-inline: auto;
  min-height: 88px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding-block: 16px;
}
.product { color: var(--orange-ink); font-size: .9375rem; font-weight: 800; letter-spacing: .08em;
           text-transform: uppercase; margin: 0; }
h1, h2, h3, h4 { line-height: 1.2; }
h1 { margin: 2px 0 0; font-size: 2.1rem; letter-spacing: -.02em; }
.header-row nav { display: flex; flex-wrap: wrap; gap: 8px 24px; }
.header-row a { color: var(--ink); font-weight: 650; text-decoration: none; }
.doc {
  width: min(1840px, calc(100% - 64px));
  margin-inline: auto;
  display: grid;
  grid-template-columns: clamp(250px, 17vw, 320px) minmax(0, 1fr);
  gap: 40px;
  padding-block: 32px 48px;
  align-items: start;
}
.toc { position: sticky; top: 16px; display: grid; gap: 4px; align-content: start;
       border-right: 1px solid var(--line); padding-right: 20px; }
.toc .toc-label { margin: 0 0 8px; color: var(--muted); font-size: .875rem; font-weight: 800;
                  letter-spacing: .1em; text-transform: uppercase; }
.toc a { display: block; padding: 7px 10px; border-radius: 8px; border-inline-start: 4px solid transparent;
         color: var(--ink); text-decoration: none; font-weight: 650; line-height: 1.3; }
.toc a:hover { background: var(--panel); border-inline-start-color: var(--orange); }
.toc a.sub { margin-inline-start: 14px; font-weight: 500; font-size: 1rem; color: var(--muted); }
.toc a small { display: block; font-weight: 500; color: var(--muted); }
main { min-width: 0; }
section + section { margin-top: 36px; }
.section-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 6px 18px;
  margin-bottom: 14px;
}
h2 { margin: 0; font-size: 1.65rem; letter-spacing: -.015em; }
.count, .finding-head p, .transition-action, .screens span { color: var(--muted); }
.count { font-size: 1rem; }
.finding, .map, .empty {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 12px;
}
.finding {
  --accent: var(--orange-ink);
  --tint: var(--orange-tint);
  border-inline-start: 6px solid var(--orange);
  padding: 24px 28px;
}
.finding[data-kind="crash" i], .finding[data-kind="freeze" i] { --accent: var(--ink); --tint: var(--orange); }
.finding + .finding { margin-top: 16px; }
.finding-head {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--line);
}
.kind {
  width: fit-content;
  border-radius: 999px;
  background: var(--tint);
  color: var(--accent);
  font-size: 1rem;
  font-weight: 800;
  padding: 3px 14px;
}
h3 { margin: 0; font-size: 1.4rem; }
.finding-head p { margin: 0; font-size: 1rem; }
.finding-body {
  display: grid;
  justify-items: start;
  gap: 16px;
  padding-top: 16px;
}
.snapshots {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  width: 100%;
}
figure { margin: 0; background: var(--page); border: 1px solid var(--line); border-radius: 10px; padding: 10px; }
img {
  display: block;
  width: 100%;
  max-height: 520px;
  object-fit: contain;
  background: var(--cockpit);
  border-radius: 6px;
}
figcaption { margin-bottom: 8px; color: var(--ink); font-size: .9375rem; font-weight: 800;
             letter-spacing: .08em; text-transform: uppercase; }
figure:last-child figcaption { color: var(--orange-ink); }
h4 { margin: 0 0 6px; font-size: 1.0625rem; }
.replay ol, .facts { margin: 0; padding-inline-start: 24px; }
.replay p { margin: 4px 0 0; }
.finding details { width: 100%; padding-top: 12px; border-top: 1px solid var(--line); }
.finding summary { cursor: pointer; font-weight: 700; }
.finding details h4 { margin-top: 10px; }
.finding details a { display: inline-block; margin-top: 6px; }
.facts li { white-space: pre-wrap; }
a { color: var(--link); text-underline-offset: 3px; }
.test-link { font-weight: 700; }
.map {
  display: grid;
  grid-template-columns: minmax(0, 4fr) minmax(0, 6fr);
  gap: 24px;
  padding: 20px 24px;
}
.screens, .transitions { list-style: none; margin: 0; padding: 0; }
.screens { display: grid; align-content: start; gap: 8px; }
.screens li { padding: 10px 14px; border-radius: 8px; background: var(--page); border: 1px solid var(--line); }
.screens span { display: block; font-size: 1rem; }
.screens li:target { outline: 2px solid var(--blue); }
.transitions { margin-top: 5px; }
.transitions li { padding-block: 6px; }
.transitions li + li { border-top: 1px solid var(--line); }
.transition-action { display: block; font-size: 1rem; }
.empty { margin: 0; padding: 16px 20px; }
@media (max-width: 900px) {
  .doc { grid-template-columns: 1fr; gap: 20px; }
  .toc { position: static; border-right: 0; border-bottom: 1px solid var(--line); padding: 0 0 12px; }
}
@media (max-width: 720px) {
  .doc, .header-row { width: calc(100% - 28px); }
  .header-row { flex-wrap: wrap; }
  .map { grid-template-columns: 1fr; gap: 12px; }
  .snapshots { grid-template-columns: 1fr; }
  .finding-head { grid-template-columns: auto minmax(0, 1fr); }
  .finding-head p { grid-column: 1 / -1; }
}
"""
