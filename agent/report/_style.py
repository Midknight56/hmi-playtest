# SPDX-License-Identifier: Apache-2.0
"""The report stylesheet travels inside the generated page."""

STYLE = """
:root {
  color-scheme: light;
  background: #eef2f5;
  color: #172630;
  font: 16px/1.5 system-ui, sans-serif;
}
* { box-sizing: border-box; }
body { margin: 0; overflow-wrap: anywhere; }
.wrap { width: min(1120px, calc(100% - 48px)); margin-inline: auto; }
.masthead { background: #152630; color: #f5f8fa; border-bottom: 4px solid #4e7888; }
.header-row {
  min-height: 122px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding-block: 20px;
}
.product { color: #b8ceda; font-size: .875rem; font-weight: 700; margin: 0; }
h1, h2, h3, h4 { line-height: 1.2; }
h1 { margin: 2px 0 0; font-size: 2.1rem; letter-spacing: -.02em; }
.header-row nav { display: flex; flex-wrap: wrap; gap: 20px; }
.header-row a { color: #e5eff4; }
main { padding-block: 28px 40px; }
section + section { margin-top: 28px; }
.section-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 6px 18px;
  margin-bottom: 12px;
}
h2 { margin: 0; font-size: 1.45rem; letter-spacing: -.015em; }
.count, .finding-head p, .transition-action, .screens span { color: #485d6b; }
.count { font-size: .875rem; }
.finding, .map, .empty {
  background: #fff;
  border: 1px solid #cdd7dc;
  border-radius: 10px;
}
.finding {
  --accent: #97600d;
  --tint: #fff1d4;
  border-inline-start: 5px solid var(--accent);
  padding: 16px 20px;
}
.finding[data-kind="crash" i], .finding[data-kind="freeze" i] {
  --accent: #a32934;
  --tint: #fde7ea;
}
.finding + .finding { margin-top: 14px; }
.finding-head {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 10px;
  padding-bottom: 12px;
  border-bottom: 1px solid #dbe3e7;
}
.kind {
  width: fit-content;
  border-radius: 5px;
  background: var(--tint);
  color: var(--accent);
  font-size: .875rem;
  font-weight: 700;
  padding: 3px 9px;
}
h3 { margin: 0; font-size: 1.15rem; }
.finding-head p { margin: 0; font-size: .875rem; }
.finding-body {
  display: grid;
  justify-items: start;
  gap: 14px;
  padding-top: 12px;
}
.snapshots {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  width: 100%;
}
figure { margin: 0; }
img {
  display: block;
  width: 100%;
  max-height: 320px;
  object-fit: contain;
  background: #16252f;
  border-radius: 6px;
}
figcaption { margin-bottom: 5px; color: #485d6b; font-size: .875rem; }
h4 { margin: 0 0 4px; font-size: .94rem; }
.replay ol, .facts { margin: 0; padding-inline-start: 23px; }
.replay p { margin: 4px 0 0; }
.finding details { width: 100%; padding-top: 10px; border-top: 1px solid #dbe3e7; }
.finding summary { cursor: pointer; font-weight: 650; }
.finding details h4 { margin-top: 10px; }
.finding details a { display: inline-block; margin-top: 6px; }
.facts li { white-space: pre-wrap; }
a { color: #175675; text-underline-offset: 3px; }
.test-link { font-weight: 650; }
.map {
  display: grid;
  grid-template-columns: minmax(0, 4fr) minmax(0, 6fr);
  gap: 20px;
  padding: 16px 20px;
}
.screens, .transitions { list-style: none; margin: 0; padding: 0; }
.screens { display: grid; align-content: start; gap: 8px; }
.screens li { padding: 8px 12px; border-radius: 5px; background: #eef3f6; }
.screens span { display: block; font-size: .875rem; }
.screens li:target { outline: 2px solid #175675; }
.transitions { margin-top: 5px; }
.transitions li { padding-block: 5px; }
.transitions li + li { border-top: 1px solid #dbe3e7; }
.transition-action { display: block; font-size: .875rem; }
.empty { margin: 0; padding: 16px 20px; }
@media (max-width: 720px) {
  .wrap { width: calc(100% - 28px); }
  .header-row { flex-wrap: wrap; }
  .map { grid-template-columns: 1fr; gap: 12px; }
  .finding-head { grid-template-columns: auto minmax(0, 1fr); }
  .finding-head p { grid-column: 1 / -1; }
}
"""
