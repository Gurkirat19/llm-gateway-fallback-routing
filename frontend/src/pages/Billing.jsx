/*!
  * Muse Ant Design Dashboard - v1.0.0 · Copyright 2021 Creative Tim
  * Licensed under MIT. Adapted from pages/Billing.js card/table pattern:
  * per-team budgets, token budgets and token-bucket levels.
*/
import { Card, Col, Row, Typography, Progress, Tag } from "antd";
import { TEAMS, money } from "../gateway";

export default function Billing({ g }) {
  const { Title, Paragraph } = Typography;
  return (
    <div className="layout-content">
      <Row gutter={[24, 0]}>
        <Col xs={24} className="mb-24">
          <Card bordered={false} className="criclebox cardbody h-full">
            <Title level={5}>Billing &amp; Budgets</Title>
            <Paragraph className="lastweek">
              hard USD + token budgets checked before spend — over budget returns 402, nothing spent
            </Paragraph>
            <div className="ant-list-box table-responsive">
              <table className="width-100">
                <thead>
                  <tr>
                    <th>TEAM</th><th>SPENT</th><th>BUDGET LEFT</th><th>TOKENS</th>
                    <th>TOKEN BUCKET</th><th>STATUS</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(TEAMS).map(([id, t]) => {
                    const spent = g.state.spent[id];
                    const remaining = Math.max(0, t.budget - spent);
                    return (
                      <tr key={id}>
                        <td><Title level={5} style={{ margin: 0 }}>{t.label}</Title></td>
                        <td>{money(spent)}</td>
                        <td>
                          {money(remaining)} / ${t.budget < 0.01 ? "≈0" : t.budget.toFixed(2)}
                          <Progress strokeColor="#c9f31d" format={(v) => `${v.toFixed(1)}%`}
                            percent={t.budget > 0 ? Math.min(100, (remaining / t.budget) * 100) : 0}
                            size="small"
                            status={remaining <= 0 ? "exception" : "active"}
                          />
                        </td>
                        <td>{g.state.tokens[id].toLocaleString()} / {t.tokenBudget.toLocaleString()}</td>
                        <td>
                          {g.state.bucket[id].toFixed(1)} / {t.cap} · {t.refillMin}/min
                          <Progress strokeColor="#c9f31d" format={(v) => `${v.toFixed(1)}%`} percent={(g.state.bucket[id] / t.cap) * 100} size="small" status="active" />
                        </td>
                        <td>
                          <Tag color={id === g.team ? "green" : "default"}>
                            {id === g.team ? "ACTIVE TEAM" : "SEEDED"}
                          </Tag>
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
