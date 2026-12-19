/*!
  * Muse Ant Design Dashboard - v1.0.0 · Copyright 2021 Creative Tim
  * Licensed under MIT. Adapted from pages/Home.js: same stat criclebox
  * row (icon-box + number), chart row (EChart + LineChart), projects
  * table + Timeline row. Template demo data replaced with gateway state;
  * console card added for team/prompt/mode.
*/
import {
  Card, Col, Row, Typography, Progress, Button, Timeline, Radio, Input, Tag, Switch, Alert,
} from "antd";
import { SendOutlined } from "@ant-design/icons";
import EChart from "../components/chart/EChart";
import LineChart from "../components/chart/LineChart";
import { PROVIDERS, TEAMS, money } from "../gateway";

// Stat icons copied from template Home.js (dollor/profile/heart/cart)
const svgIcon = (d) => (
  <svg width="22" height="22" viewBox="0 0 20 20" fill="none" xmlns="http://www.w3.org/2000/svg">
    <path d={d} fill="#10130a" fillRule="evenodd" clipRule="evenodd" />
  </svg>
);
const ICONS = {
  dollor: "M8.43338 7.41784C8.58818 7.31464 8.77939 7.2224 9 7.15101L9.00001 8.84899C8.77939 8.7776 8.58818 8.68536 8.43338 8.58216C8.06927 8.33942 8 8.1139 8 8C8 7.8861 8.06927 7.66058 8.43338 7.41784ZM11 12.849L11 11.151C11.2206 11.2224 11.4118 11.3146 11.5666 11.4178C11.9308 11.6606 12 11.8861 12 12C12 12.1139 11.9308 12.3394 11.5666 12.5822C11.4118 12.6854 11.2206 12.7776 11 12.849ZM10 18C14.4183 18 18 14.4183 18 10C18 5.58172 14.4183 2 10 2C5.58172 2 2 5.58172 2 10C2 14.4183 5.58172 18 10 18ZM11 5C11 4.44772 10.5523 4 10 4C9.44772 4 9 4.44772 9 5V5.09199C8.3784 5.20873 7.80348 5.43407 7.32398 5.75374C6.6023 6.23485 6 7.00933 6 8C6 8.99067 6.6023 9.76515 7.32398 10.2463C7.80348 10.5659 8.37841 10.7913 9.00001 10.908L9.00002 12.8492C8.60902 12.7223 8.31917 12.5319 8.15667 12.3446C7.79471 11.9275 7.16313 11.8827 6.74599 12.2447C6.32885 12.6067 6.28411 13.2382 6.64607 13.6554C7.20855 14.3036 8.05956 14.7308 9 14.9076L9 15C8.99999 15.5523 9.44769 16 9.99998 16C10.5523 16 11 15.5523 11 15L11 14.908C11.6216 14.7913 12.1965 14.5659 12.676 14.2463C13.3977 13.7651 14 12.9907 14 12C14 11.0093 13.3977 10.2348 12.676 9.75373C12.1965 9.43407 11.6216 9.20873 11 9.09199L11 7.15075C11.391 7.27771 11.6808 7.4681 11.8434 7.65538C12.2053 8.07252 12.8369 8.11726 13.254 7.7553C13.6712 7.39335 13.7159 6.76176 13.354 6.34462C12.7915 5.69637 11.9405 5.26915 11 5.09236V5Z",
  profile: "M9 6C9 7.65685 7.65685 9 6 9C4.34315 9 3 7.65685 3 6C3 4.34315 4.34315 3 6 3C7.65685 3 9 4.34315 9 6ZM17 6C17 7.65685 15.6569 9 14 9C12.3431 9 11 7.65685 11 6C11 4.34315 12.3431 3 14 3C15.6569 3 17 4.34315 17 6ZM12.9291 17C12.9758 16.6734 13 16.3395 13 16C13 14.3648 12.4393 12.8606 11.4998 11.6691C12.2352 11.2435 13.0892 11 14 11C16.7614 11 19 13.2386 19 16V17H12.9291ZM6 11C8.76142 11 11 13.2386 11 16V17H1V16C1 13.2386 3.23858 11 6 11Z",
  heart: "M3.17157 5.17157C4.73367 3.60948 7.26633 3.60948 8.82843 5.17157L10 6.34315L11.1716 5.17157C12.7337 3.60948 15.2663 3.60948 16.8284 5.17157C18.3905 6.73367 18.3905 9.26633 16.8284 10.8284L10 17.6569L3.17157 10.8284C1.60948 9.26633 1.60948 6.73367 3.17157 5.17157Z",
  cart: "M10 2C7.79086 2 6 3.79086 6 6V7H5C4.49046 7 4.06239 7.38314 4.00612 7.88957L3.00612 16.8896C2.97471 17.1723 3.06518 17.455 3.25488 17.6669C3.44458 17.8789 3.71556 18 4 18H16C16.2844 18 16.5554 17.8789 16.7451 17.6669C16.9348 17.455 17.0253 17.1723 16.9939 16.8896L15.9939 7.88957C15.9376 7.38314 15.5096 7 15 7H14V6C14 3.79086 12.2091 2 10 2ZM12 7V6C12 4.89543 11.1046 4 10 4C8.89543 4 8 4.89543 8 6V7H12ZM6 10C6 9.44772 6.44772 9 7 9C7.55228 9 8 9.44772 8 10C8 10.5523 7.55228 11 7 11C6.44772 11 6 10.5523 6 10ZM13 9C12.4477 9 12 9.44772 12 10C12 10.5523 12.4477 11 13 11C13.5523 11 14 10.5523 14 10C14 9.44772 13.5523 9 13 9Z",
};

function providerStatus(p, down, nokey, circuitOpenUntil) {
  if (nokey.has(p.name)) return { tag: "NO KEY — SKIPPED", color: "default" };
  if (Date.now() < (circuitOpenUntil[p.name] || 0)) return { tag: "CIRCUIT OPEN", color: "orange" };
  if (down.has(p.name)) return { tag: "DOWN", color: "red" };
  return { tag: "HEALTHY", color: "green" };
}

export default function Home({ g }) {
  const { Title, Text, Paragraph } = Typography;
  const team = TEAMS[g.team];
  const spent = g.state.spent[g.team];
  const remaining = Math.max(0, team.budget - spent);
  const bucketAvail = g.state.bucket[g.team];

  const count = [
    { today: "Requests", title: String(g.state.requests), persent: g.mode === "live" ? "LIVE" : "SIM", icon: svgIcon(ICONS.profile), bnb: "bnb2" },
    { today: "Fallbacks", title: String(g.state.fallbacks), persent: g.state.requests ? `${Math.round((g.state.fallbacks / g.state.requests) * 100)}%` : "0%", icon: svgIcon(ICONS.heart), bnb: g.state.fallbacks ? "redtext" : "bnb2" },
    { today: "Total Spent", title: money(g.state.totalSpent), persent: team.label, icon: svgIcon(ICONS.dollor), bnb: "bnb2" },
    { today: "Budget Remaining", title: money(remaining), persent: `of $${team.budget < 0.01 ? "≈0" : team.budget.toFixed(2)}`, icon: svgIcon(ICONS.cart), bnb: "bnb2" },
  ];

  const shownProviders = PROVIDERS.filter(
    (p) => !g.search || p.name.includes(g.search.toLowerCase()) || p.model.toLowerCase().includes(g.search.toLowerCase())
  );

  const timelineItems = g.trace.length
    ? g.trace.map((t, i) => ({
        key: i,
        color: t.status === "success" ? "green" : t.status.includes("skip") || t.status === "circuit_open" ? "gray" : "red",
        children: (
          <>
            <Title level={5} style={{ margin: 0 }}>
              {t.provider} — {String(t.status).replaceAll("_", " ")}
            </Title>
            <Text type="secondary">
              {t.detail || t.error || [t.latency_ms != null ? `${t.latency_ms} ms` : "", t.attempt ? `attempt ${t.attempt}` : ""].filter(Boolean).join(" · ")}
            </Text>
          </>
        ),
      }))
    : [{ key: 0, color: "gray", children: <Text type="secondary">No request yet — send one from the console.</Text> }];

  return (
    <div className="layout-content">
      <Row className="rowgap-vbox" gutter={[24, 0]}>
        {count.map((c, index) => (
          <Col key={index} xs={24} sm={12} md={12} lg={6} xl={6} className="mb-24">
            <Card bordered={false} className="criclebox">
              <div className="number">
                <Row align="middle" gutter={[24, 0]}>
                  <Col xs={18}>
                    <span>{c.today}</span>
                    <Title level={3}>
                      {c.title} <small className={c.bnb}>{c.persent}</small>
                    </Title>
                  </Col>
                  <Col xs={6}>
                    <div className="icon-box">{c.icon}</div>
                  </Col>
                </Row>
              </div>
            </Card>
          </Col>
        ))}
      </Row>

      <Row gutter={[24, 0]}>
        <Col xs={24} sm={24} md={12} lg={12} xl={10} className="mb-24">
          <Card bordered={false} className="criclebox h-full">
            <EChart
              providers={PROVIDERS}
              costByProvider={g.state.costByProvider}
              requests={g.state.requests}
              fallbacks={g.state.fallbacks}
              totalSpent={g.state.totalSpent}
              money={money}
            />
          </Card>
        </Col>
        <Col xs={24} sm={24} md={12} lg={12} xl={14} className="mb-24">
          <Card bordered={false} className="criclebox h-full">
            <LineChart latencies={g.state.latencies} />
          </Card>
        </Col>
      </Row>

      <Row gutter={[24, 0]}>
        <Col xs={24} lg={14} className="mb-24">
          <Card bordered={false} className="criclebox cardbody h-full">
            <div className="project-ant">
              <div>
                <Title level={5}>Gateway Console</Title>
                <Paragraph className="lastweek">
                  {g.mode === "live" ? "live FastAPI backend" : "simulation mirrors backend logic"}
                  <span className="blue">{g.mode === "live" ? "LIVE" : "SIM"}</span>
                </Paragraph>
              </div>
              <div className="ant-filtertabs">
                <Radio.Group value={g.mode} onChange={(e) => g.onMode(e.target.value)}>
                  <Radio.Button value="sim">SIMULATION</Radio.Button>
                  <Radio.Button value="live">LIVE API</Radio.Button>
                </Radio.Group>
              </div>
            </div>
            <Text type="secondary">Calling team (API key + budget + rate limit)</Text>
            <div style={{ margin: "10px 0 16px" }}>
              <Radio.Group value={g.team} onChange={(e) => g.onTeam(e.target.value)} buttonStyle="solid">
                {Object.entries(TEAMS).map(([id, t]) => (
                  <Radio.Button key={id} value={id}>
                    {t.label} · ${t.budget < 0.01 ? "≈0" : t.budget.toFixed(2)}
                  </Radio.Button>
                ))}
              </Radio.Group>
            </div>
            <Input.TextArea
              value={g.prompt}
              onChange={(e) => g.onPrompt(e.target.value)}
              maxLength={20000}
              rows={3}
              placeholder="Explain token buckets in one line"
              onPressEnter={(e) => {
                if (!e.shiftKey) {
                  e.preventDefault();
                  g.onSend();
                }
              }}
            />
            <div style={{ marginTop: 14, display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
              <Button type="primary" icon={<SendOutlined />} loading={g.sending} onClick={g.onSend}>
                Send through gateway
              </Button>
              <Text type="secondary">{g.modeNote}</Text>
            </div>
            {g.result && (
              <Alert
                style={{ marginTop: 16 }}
                type={g.result.error ? "error" : "success"}
                showIcon
                message={
                  g.result.error
                    ? `${g.result.error ? g.result.error + " · " : ""}${g.result.detail}`
                    : `${g.result.provider}${g.result.fallback_used ? " (fallback)" : ""} · ${Math.round(g.result.latency_ms)} ms · ${(g.result.prompt_tokens + g.result.completion_tokens).toLocaleString()} tokens · ${money(g.result.cost_usd)}`
                }
                description={g.result.error ? undefined : g.result.content}
              />
            )}
            <Row gutter={[24, 0]} style={{ marginTop: 20 }}>
              <Col xs={24} md={12}>
                <Text type="secondary">
                  Team budget — spent {money(spent)} of ${team.budget.toFixed(2)} · tokens{" "}
                  {g.state.tokens[g.team].toLocaleString()} / {team.tokenBudget.toLocaleString()}
                  {g.team === "tiny" ? " · near-zero on purpose, sending returns 402" : ""}
                </Text>
                <Progress strokeColor="#c9f31d" format={(v) => `${v.toFixed(1)}%`}
                  percent={team.budget > 0 ? Math.min(100, (remaining / team.budget) * 100) : 0}
                  size="small"
                  status={remaining <= 0 ? "exception" : "active"}
                />
              </Col>
              <Col xs={24} md={12}>
                <Text type="secondary">
                  Token bucket — {bucketAvail.toFixed(1)} / {team.cap} · refills {team.refillMin}/min ·
                  empty bucket returns 429 + Retry-After
                </Text>
                <Progress strokeColor="#c9f31d" format={(v) => `${v.toFixed(1)}%`} percent={(bucketAvail / team.cap) * 100} size="small" status="active" />
              </Col>
            </Row>
          </Card>
        </Col>

        <Col xs={24} lg={10} className="mb-24">
          <Card bordered={false} className="criclebox h-full">
            <div className="timeline-box">
              <Title level={5}>Routing Trace</Title>
              <Paragraph className="lastweek">
                every hop auditable <span className="bnb2">{g.trace.length} events</span>
              </Paragraph>
              <Timeline items={timelineItems} />
            </div>
          </Card>
        </Col>
      </Row>

      <Row gutter={[24, 0]}>
        <Col xs={24} className="mb-24">
          <Card bordered={false} className="criclebox cardbody h-full">
            <div className="project-ant">
              <div>
                <Title level={5}>Provider Chain</Title>
                <Paragraph className="lastweek">
                  fallback order <span className="blue">{PROVIDERS.map((p) => p.name).join(" → ")}</span>
                </Paragraph>
              </div>
            </div>
            <div className="ant-list-box table-responsive">
              <table className="width-100">
                <thead>
                  <tr>
                    <th>PROVIDER</th>
                    <th>MODEL</th>
                    <th>SPEND</th>
                    <th>STATUS</th>
                    <th>KILL / REVIVE</th>
                  </tr>
                </thead>
                <tbody>
                  {shownProviders.map((p) => {
                    const st = providerStatus(p, g.down, g.nokey, g.state.circuitOpenUntil);
                    return (
                      <tr key={p.name}>
                        <td>
                          <Title level={5} style={{ margin: 0 }}>{p.label}</Title>
                        </td>
                        <td>{p.model}</td>
                        <td>{money(g.state.costByProvider[p.name] || 0)}</td>
                        <td>
                          <Tag color={st.color}>{st.tag}</Tag>
                        </td>
                        <td>
                          <Switch
                            checked={!g.down.has(p.name)}
                            disabled={g.nokey.has(p.name)}
                            checkedChildren="UP"
                            unCheckedChildren="DOWN"
                            onChange={() => g.onToggleProvider(p.name)}
                          />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>
        </Col>
      </Row>
    </div>
  );
}
