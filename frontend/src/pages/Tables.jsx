/*!
  * Muse Ant Design Dashboard - v1.0.0 · Copyright 2021 Creative Tim
  * Licensed under MIT. Adapted from pages/Tables.js table pattern:
  * provider chain detail with kill/revive switches.
*/
import { Card, Col, Row, Typography, Tag, Switch, Progress } from "antd";
import { PROVIDERS, money } from "../gateway";

export default function Tables({ g }) {
  const { Title, Paragraph, Text } = Typography;
  return (
    <div className="layout-content">
      <Row gutter={[24, 0]}>
        <Col xs={24} className="mb-24">
          <Card bordered={false} className="criclebox cardbody h-full">
            <Title level={5}>Providers</Title>
            <Paragraph className="lastweek">
              ordered fallback chain — retries, then reroute, circuit breaker after repeated exhaustion
            </Paragraph>
            <div className="ant-list-box table-responsive">
              <table className="width-100">
                <thead>
                  <tr>
                    <th>#</th><th>PROVIDER</th><th>MODEL</th><th>PRICE / 1K (IN · OUT)</th>
                    <th>SPEND</th><th>STATUS</th><th>KILL / REVIVE</th>
                  </tr>
                </thead>
                <tbody>
                  {PROVIDERS.filter((p) => !g.search || p.name.includes(g.search.toLowerCase())).map((p, i) => {
                    const nokey = g.nokey.has(p.name);
                    const down = g.down.has(p.name);
                    const open = Date.now() < (g.state.circuitOpenUntil[p.name] || 0);
                    return (
                      <tr key={p.name}>
                        <td>{i + 1}</td>
                        <td><Title level={5} style={{ margin: 0 }}>{p.label}</Title></td>
                        <td>{p.model}</td>
                        <td>${p.price[0]} · ${p.price[1]}</td>
                        <td>{money(g.state.costByProvider[p.name] || 0)}</td>
                        <td>
                          <Tag color={nokey ? "default" : open ? "orange" : down ? "red" : "green"}>
                            {nokey ? "NO KEY — SKIPPED" : open ? "CIRCUIT OPEN" : down ? "DOWN" : "HEALTHY"}
                          </Tag>
                        </td>
                        <td>
                          <Switch
                            checked={!down}
                            disabled={nokey}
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
            <Text type="secondary">
              In Live API mode, killing a provider sends it in <code>simulate_failure</code> (demo toggle,
              env-gated server-side). Unconfigured providers are skipped exactly as in production.
            </Text>
            <div style={{ marginTop: 16 }}>
              <Text type="secondary">Chain health</Text>
              <Progress strokeColor="#c9f31d" format={(v) => `${v.toFixed(1)}%`}
                percent={(PROVIDERS.filter((p) => !g.down.has(p.name) && !g.nokey.has(p.name)).length / PROVIDERS.length) * 100}
                size="small"
                status="active"
              />
            </div>
          </Card>
        </Col>
      </Row>
    </div>
  );
}
