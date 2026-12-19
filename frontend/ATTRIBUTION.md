# Frontend attribution

This frontend is built from the **Muse Ant Design Dashboard** template by
Creative Tim (https://www.creative-tim.com/product/muse-ant-design-dashboard),
downloaded by the project owner and used under the MIT License — see
`LICENSE-MUSE-ANT-DESIGN-DASHBOARD` in this directory.

Reused from the template (copied/adapted, copyright headers retained in files):
- `src/components/layout/Main.jsx` — from template `components/layout/Main.js`
  (Layout + Drawer + Sider + Header + Content + Footer shell)
- `src/components/layout/Sidenav.jsx` — from `components/layout/Sidenav.js`
  (brand, icon Menu, aside-footer help box; menu items relabelled)
- `src/components/layout/Header.jsx` — from `components/layout/Header.js`
  (breadcrumb, page title, search input, bell badge, settings drawer pattern)
- `src/components/layout/Footer.jsx` — from `components/layout/Footer.js`
- `src/components/chart/LineChart.jsx`, `EChart.jsx` and `configs/` — from
  template `components/chart/` (ApexCharts area/bar chart patterns)
- `src/pages/Home.jsx` — from template `pages/Home.js` (stat `criclebox` row,
  chart row, projects table + Timeline row patterns)
- `src/assets/styles/main.css`, `responsive.css` — template stylesheets,
  copied verbatim except three unused sign-in/sign-up/credit-card
  background-image references removed (1.4 MB of unused photos); dark
  adaptation lives in `src/assets/styles/dark.css`
  layered on top (no white backgrounds).
- `src/assets/images/logo.png` — template logo asset.

Changes: React 17→18, Ant Design 4→5 (dark algorithm), CRA→Vite,
react-router replaced with in-app view state, template demo data replaced
with live gateway state (teams, providers, budgets, traces).
